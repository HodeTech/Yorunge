"""Bounded image headers, multipart request and Platform detect response."""

from __future__ import annotations

import re
import struct
import zlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID, uuid4

from yorunge.application.inference import field_header, model, object_value, payload, usage
from yorunge.application.response_json import check_response_secrets, scan_for_secret
from yorunge.domain.credentials import SecretValue
from yorunge.domain.errors import YorungeError
from yorunge.domain.vision import DETECTIONS_LIMIT, IMAGE_BYTES, IMAGE_EDGE, VisionResult
from yorunge.domain.wire_limits import JSON_LIMIT

_PNG = b"\x89PNG\r\n\x1a\n"
_PNG_CHUNK_NAME = re.compile(rb"[A-Za-z]{4}")
_JPEG_FRAMES = frozenset({0xC0, 0xC1, 0xC2})
_PNG_DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
_JPEG_RESTARTS = range(0xD0, 0xD8)


@dataclass(frozen=True, slots=True)
class Image:
    content: bytes = field(repr=False)
    kind: Literal["png", "jpeg"]
    width: int
    height: int


def _dimensions(width: int, height: int) -> tuple[int, int]:
    if not (1 <= width <= IMAGE_EDGE and 1 <= height <= IMAGE_EDGE):
        raise YorungeError("input_budget_exceeded")
    return width, height


_PNG_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_ADAM7 = (
    (0, 0, 8, 8),
    (4, 0, 8, 8),
    (0, 4, 4, 8),
    (2, 0, 4, 4),
    (0, 2, 2, 4),
    (1, 0, 2, 2),
    (0, 1, 1, 2),
)
_PNG_BLOCK = 32 * 1024


class _PngScanlines:
    """Verify the compressed stream and scanline boundaries without retaining pixels."""

    def __init__(self, width: int, height: int, pixel_bits: int, interlace: int) -> None:
        passes = _ADAM7 if interlace else ((0, 0, 1, 1),)
        layout = []
        for x, y, dx, dy in passes:
            columns = (width - x + dx - 1) // dx
            rows = (height - y + dy - 1) // dy
            if columns > 0 and rows > 0:
                layout.append((rows, (columns * pixel_bits + 7) // 8 + 1))
        self.expected = sum(rows * size for rows, size in layout)
        self.rows = (size for rows, size in layout for _ in range(rows))
        self.filter_offset = 0
        self.produced = 0
        self.inflater = zlib.decompressobj()

    def add(self, chunk: memoryview) -> None:
        pending: bytes | memoryview = chunk
        while pending:
            try:
                block = self.inflater.decompress(pending, _PNG_BLOCK)
            except zlib.error:
                raise YorungeError("input_invalid") from None
            if self.inflater.unused_data:
                raise YorungeError("input_invalid")
            end = self.produced + len(block)
            if end > self.expected:
                raise YorungeError("input_invalid")
            while self.filter_offset < end:
                if block[self.filter_offset - self.produced] > 4:
                    raise YorungeError("input_invalid")
                self.filter_offset += next(self.rows)
            self.produced = end
            pending = self.inflater.unconsumed_tail

    def finish(self) -> None:
        if not self.inflater.eof or self.produced != self.expected:
            raise YorungeError("input_invalid")


def _png_size(data: bytes) -> tuple[int, int]:
    view = memoryview(data)
    position = len(_PNG)
    width = height = 0
    has_data = False
    started_data = False
    past_data = False
    palette = False
    color = depth = 0
    pixels: _PngScanlines | None = None
    while position + 12 <= len(data):
        size, kind = struct.unpack_from(">I4s", view, position)
        end = position + 12 + size
        if end > len(data) or _PNG_CHUNK_NAME.fullmatch(kind) is None:
            break
        crc = struct.unpack_from(">I", view, end - 4)[0]
        if zlib.crc32(view[position + 4 : end - 4]) != crc:
            break
        if width == 0:
            if kind != b"IHDR" or size != 13:
                break
            width, height = _dimensions(*struct.unpack_from(">II", view, position + 8))
            depth, color, compression, filtering, interlace = data[position + 16 : end - 4]
            if depth not in _PNG_DEPTHS.get(color, ()) or compression or filtering or interlace > 1:
                break
            pixels = _PngScanlines(width, height, depth * _PNG_CHANNELS[color], interlace)
        elif kind == b"PLTE":
            max_palette = (1 << depth) if color == 3 else 256
            if (
                started_data
                or palette
                or not 3 <= size <= max_palette * 3
                or size % 3
                or color in (0, 4)
            ):
                break
            palette = True
        elif kind == b"IDAT":
            if past_data or (color == 3 and not palette):
                break
            assert pixels is not None
            pixels.add(view[position + 8 : end - 4])
            started_data = True
            has_data = has_data or size > 0
        elif kind == b"IEND" and has_data and size == 0 and end == len(data):
            assert pixels is not None
            pixels.finish()
            return width, height
        elif kind in (b"IHDR", b"IEND", b"acTL", b"fcTL", b"fdAT") or kind[0] & 0x20 == 0:
            break
        else:
            past_data = started_data
        position = end
    raise YorungeError("input_invalid")


def _jpeg_quantization_tables(data: bytes, start: int, end: int, tables: set[int]) -> None:
    if start == end:
        raise YorungeError("input_invalid")
    while start < end:
        precision, table = divmod(data[start], 16)
        if precision > 1 or table > 3:
            raise YorungeError("input_invalid")
        start += 1 + 64 * (precision + 1)
        if start > end:
            raise YorungeError("input_invalid")
        tables.add(table)


def _jpeg_size(data: bytes) -> tuple[int, int]:
    position = 2
    size: tuple[int, int] | None = None
    scan = False
    has_scan = False
    scan_has_data = False
    frame_components: dict[int, int] = {}
    tables: set[int] = set()
    while position + 2 <= len(data):
        if scan:
            marker_offset = data.find(b"\xff", position)
            if marker_offset < 0:
                break
            scan_has_data = scan_has_data or marker_offset > position
            position = marker_offset
        if data[position] != 0xFF:
            break
        while position < len(data) and data[position] == 0xFF:
            position += 1
        if position >= len(data):
            break
        marker = data[position]
        if scan and (marker == 0 or marker in _JPEG_RESTARTS):
            scan_has_data = scan_has_data or marker == 0
            position += 1
            continue
        if scan and not scan_has_data:
            break
        if marker == 0xD9:
            if size is not None and has_scan and position == len(data) - 1:
                return size
            break
        if marker in (0, 1, 0xD8) or marker in _JPEG_RESTARTS or position + 3 > len(data):
            break
        length = int.from_bytes(data[position + 1 : position + 3], "big")
        end = position + length + 1
        if length < 2 or end > len(data) - 2:
            break
        if marker in _JPEG_FRAMES:
            if size is not None or length < 8 or data[position + 3] != 8:
                break
            height, width = struct.unpack_from(">HH", data, position + 4)
            components = data[position + 8]
            if components not in (1, 3, 4) or length != 8 + components * 3:
                break
            frame_components = dict(
                zip(data[position + 9 : end : 3], data[position + 11 : end : 3], strict=True)
            )
            if len(frame_components) != components:
                break
            size = _dimensions(width, height)
        if marker == 0xDB:
            _jpeg_quantization_tables(data, position + 3, end, tables)
        if marker == 0xDA:
            if size is None or length < 6:
                break
            scan_components = data[position + 3]
            if (
                not 1 <= scan_components <= len(frame_components)
                or length != 6 + scan_components * 2
            ):
                break
            selectors = set(data[position + 4 : position + 4 + scan_components * 2 : 2])
            if (
                len(selectors) != scan_components
                or not selectors <= frame_components.keys()
                or any(frame_components[selector] not in tables for selector in selectors)
            ):
                break
            scan = has_scan = True
            scan_has_data = False
        else:
            scan = False
        position = end
    raise YorungeError("input_invalid")


def image(data: bytes) -> Image:
    if type(data) is not bytes or not data:
        raise YorungeError("input_invalid")
    if len(data) > IMAGE_BYTES:
        raise YorungeError("input_budget_exceeded")
    if data.startswith(_PNG):
        return Image(data, "png", *_png_size(data))
    if data.startswith(b"\xff\xd8"):
        return Image(data, "jpeg", *_jpeg_size(data))
    raise YorungeError("input_invalid")


def _version_uuid(version_id: str) -> None:
    try:
        matched = str(UUID(version_id)) == version_id
    except ValueError:
        matched = False
    if not matched:
        raise YorungeError("invalid_response")


def multipart(source: Image, version_id: str) -> tuple[bytes, str]:
    _version_uuid(version_id)
    boundary = "yorunge-" + uuid4().hex
    marker = b"--" + boundary.encode("ascii")
    if marker in source.content:
        raise YorungeError("invalid_request")
    fields = (
        ("model_version_id", version_id),
        ("confidence_threshold", "0.25"),
        ("iou_threshold", "0.45"),
        ("image_size", "640"),
    )
    parts = [
        marker + f'\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        for name, value in fields
    ]
    parts.extend(
        (
            marker
            + (
                f'\r\nContent-Disposition: form-data; name="file"; '
                f'filename="image.{source.kind}"\r\n'
                f"Content-Type: image/{source.kind}\r\n\r\n"
            ).encode(),
            source.content,
            b"\r\n" + marker + b"--\r\n",
        )
    )
    encoded = b"".join(parts)
    if len(encoded) > JSON_LIMIT:
        raise YorungeError("input_budget_exceeded")
    return encoded, f"multipart/form-data; boundary={boundary}"


def _prediction(value: object) -> dict[str, object]:
    record = object_value(value)
    box = record.get("bbox")
    if (
        record.get("task") not in (None, "detect")
        or any(record.get(name) not in (None, []) for name in ("mask", "obb", "keypoints", "probs"))
        or type(box) is not list
        or len(box) != 4
        or any(type(coordinate) not in (int, float) for coordinate in box)
        or box[0] > box[2]
        or box[1] > box[3]
    ):
        raise YorungeError("invalid_response")
    return {
        "class_name": record.get("class_name"),
        "confidence": record.get("confidence"),
        "bbox": tuple(box),
    }


def vision_result(
    data: bytes,
    headers: Sequence[tuple[str, str]],
    secret: SecretValue,
    *,
    catalog_secret: SecretValue,
    profile: str,
    model_id: str,
    version_id: str,
    version_tag: str,
    source: Image,
    detected_task: bool,
) -> VisionResult:
    root = payload(data, secret)
    scan_for_secret(root, catalog_secret)
    if "data" in root:
        assertions = (
            "predictions",
            "model_version_id",
            "model_id",
            "task",
            "image_width",
            "image_height",
            "inference_ms",
            "usage",
        )
        if any(key in root for key in assertions):
            raise YorungeError("invalid_response")
        root = object_value(root["data"])
        if (
            "data" in root
            or root.get("error") is not None
            or ("success" in root and root["success"] is not True)
        ):
            raise YorungeError("invalid_response")
    rows = root.get("predictions")
    task = root.get("task")
    if (
        root.get("model_version_id") != version_id
        or ("model_id" in root and root["model_id"] != model_id)
        or task not in (None, "detect")
        or type(rows) is not list
        or len(rows) > DETECTIONS_LIMIT
        or (not rows and task != "detect" and not detected_task)
    ):
        raise YorungeError("invalid_response")
    result = model(
        VisionResult,
        {
            "profile": profile,
            "model_id": model_id,
            "version_id": version_id,
            "version_tag": version_tag,
            "request_id": field_header(headers, "x-request-id", secret),
            "usage": usage(root.get("usage")),
            "image_width": source.width,
            "image_height": source.height,
            "reported_width": root.get("image_width"),
            "reported_height": root.get("image_height"),
            "inference_ms": root.get("inference_ms"),
            "detections": tuple(_prediction(row) for row in rows),
        },
    )
    check_response_secrets(result, (secret, catalog_secret))
    return result
