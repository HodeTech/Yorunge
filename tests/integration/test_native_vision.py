"""Platform predict contract through TLS with independent synthetic credentials."""

from __future__ import annotations

import base64
import json
import os
import socket
import struct
import subprocess
import sys
import zlib
from email import policy
from email.parser import BytesParser

import pytest

from tests.fixtures.http_server import Reply, TlsServer, certificate, loopback_sockets
from yorunge import api
from yorunge.adapters import vision_http
from yorunge.adapters.http_session import HttpSession
from yorunge.adapters.http_transport import HttpxTransport
from yorunge.cli import main
from yorunge.domain.errors import YorungeError
from yorunge.domain.vision import IMAGE_BYTES, IMAGE_EDGE

CONNECT = socket.socket.connect
CONNECT_EX = socket.socket.connect_ex
GETADDRINFO = socket.getaddrinfo

MODEL = "a9a4d10c-d225-4db9-ac4f-789ba84516fc"
VERSION = "01961871-6ee3-4c5d-b54b-ca153fdafc8d"
STAMP = "2026-01-01T00:00:00Z"
KEY = "vision-credential-synthetic"
CATALOG_KEY = "catalog-credential-synthetic"
DETAIL = "/api/v1/models/owner/demo"
VERSIONS = f"/api/v1/models/{MODEL}/versions"
PREDICT = "/api/v1/inference/predict"


def png_chunk(name: bytes, value: bytes) -> bytes:
    return (
        struct.pack(">I", len(value)) + name + value + struct.pack(">I", zlib.crc32(name + value))
    )


def png(width=2, height=1):
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + png_chunk(b"IDAT", zlib.compress(b"\x00\x11\x22\x33\x44\x55\x66"))
        + png_chunk(b"IEND", b"")
    )


def response(value, *, request_id=None):
    headers = () if request_id is None else (("X-Request-ID", request_id),)
    return Reply(body=json.dumps(value).encode(), headers=headers)


def detail(**override):
    return {
        "id": MODEL,
        "owner_username": "owner",
        "slug": "demo",
        "name": "Synthetic",
        "modality": "VISION",
        "stage": "EXPERIMENTAL",
        "visibility": "PRIVATE",
        "versions_count": 1,
        "created_at": STAMP,
        "updated_at": STAMP,
    } | override


def version(**override):
    return {"id": VERSION, "version_tag": "v1", "created_at": STAMP} | override


def detected(**override):
    return {
        "model_version_id": VERSION,
        "predictions": [{"class_name": "leaf", "confidence": 0.95, "bbox": [0.1, 0.2, 1.8, 0.9]}],
        "image_width": 2,
        "image_height": 1,
        "inference_ms": 23,
    } | override


@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    return certificate(tmp_path_factory.mktemp("vision-tls"), names=("localhost",))


@pytest.fixture(autouse=True)
def actual_loopback_only():
    with loopback_sockets(CONNECT, CONNECT_EX, GETADDRINFO):
        yield


@pytest.fixture
def setup(tmp_path, monkeypatch):
    config = tmp_path / "vision.toml"
    config.write_text(
        'schema_version = 1\nactive_profile = "proof"\n\n[profiles.proof]\n'
        'platform_url = "https://localhost/api/v1"\n'
        'platform_key_env = "TEST_PLATFORM_CATALOG_KEY"\n'
        'model_inference_key_env = "TEST_PLATFORM_DETECT_KEY"\n'
    )
    path = tmp_path / "private-name.png"
    path.write_bytes(png())
    monkeypatch.setenv("TEST_PLATFORM_CATALOG_KEY", CATALOG_KEY)
    monkeypatch.setenv("TEST_PLATFORM_DETECT_KEY", KEY)
    return config, path


def rig(certificates, monkeypatch, result, *, model=None, versions=None):
    server = TlsServer(
        certificates,
        {
            DETAIL: response(detail() if model is None else model),
            VERSIONS: response([version()] if versions is None else versions),
            PREDICT: result,
        },
    )
    monkeypatch.setattr(
        vision_http,
        "HttpSession",
        lambda: HttpSession(
            transport_factory=lambda: HttpxTransport(
                transport=server.transport(hostname="localhost")
            )
        ),
    )
    return server


def test_predict_cli_uses_exact_selected_version_separate_key_and_bounded_multipart(
    certificates, monkeypatch, setup, tmp_path, capsys
):
    config, image = setup
    out = tmp_path / "detections.json"
    with rig(
        certificates,
        monkeypatch,
        response({"success": True, "data": detected()}, request_id="vision-id"),
    ) as server:
        assert (
            main(
                [
                    "inference",
                    "predict",
                    "--model",
                    "owner/demo",
                    "--version-tag",
                    "v1",
                    "--task",
                    "detect",
                    "--image",
                    str(image),
                    "--config",
                    str(config),
                    "--allow-unpriced",
                    "--result-out",
                    str(out),
                    "--output",
                    "json",
                ]
            )
            == 0
        )
    records = server.requests
    assert [(item.method, item.path) for item in records] == [
        ("GET", DETAIL),
        ("GET", VERSIONS),
        ("POST", PREDICT),
    ]
    assert [item.header("X-API-Key") for item in records] == [CATALOG_KEY, CATALOG_KEY, KEY]
    wire_type = records[-1].header("Content-Type")
    msg = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + wire_type.encode() + b"\r\n\r\n" + records[-1].body
    )
    wire_parts = tuple(msg.iter_parts())
    assert len(wire_parts) == 5
    parts = {item.get_param("name", header="Content-Disposition"): item for item in wire_parts}
    assert set(parts) == {
        "model_version_id",
        "confidence_threshold",
        "iou_threshold",
        "image_size",
        "file",
    }
    assert {
        name: part.get_payload(decode=True) for name, part in parts.items() if name != "file"
    } == {
        "model_version_id": VERSION.encode(),
        "confidence_threshold": b"0.25",
        "iou_threshold": b"0.45",
        "image_size": b"640",
    }
    assert parts["file"].get_filename() == "image.png"
    assert parts["file"].get_payload(decode=True) == image.read_bytes()
    assert image.name.encode() not in records[-1].body
    observed = capsys.readouterr()
    assert observed.err == ""
    assert observed.out.encode() == out.read_bytes()
    data = json.loads(observed.out)["data"]
    assert data["request_id"] == "vision-id"
    assert data["model_id"] == MODEL
    assert data["version_id"] == VERSION
    assert data["detections"][0]["class_name"] == "leaf"


@pytest.mark.parametrize(
    "contents",
    [
        b"not-an-image",
        png()[:-1],
        png() + b"trailing",
        png()[:33] + png_chunk(b"tEX1", b"") + png()[33:],
    ],
)
def test_invalid_image_precedes_network(certificates, monkeypatch, setup, contents):
    config, image = setup
    image.write_bytes(contents)
    with rig(certificates, monkeypatch, response(detected())) as server:
        with pytest.raises(YorungeError) as error:
            api.predict(
                "owner/demo", "v1", image, task="detect", allow_unpriced=True, config=config
            )
    assert error.value.code == "input_invalid"
    assert not server.requests


def test_predict_requires_separate_key_and_approval(certificates, monkeypatch, setup):
    config, image = setup
    with rig(certificates, monkeypatch, response(detected())) as server:
        with pytest.raises(YorungeError) as approval:
            api.predict("owner/demo", "v1", image, task="detect", config=config)
        monkeypatch.setenv("TEST_PLATFORM_DETECT_KEY", CATALOG_KEY)
        with pytest.raises(YorungeError) as key:
            api.predict(
                "owner/demo", "v1", image, task="detect", allow_unpriced=True, config=config
            )
    assert approval.value.code == "approval_required"
    assert key.value.code == "invalid_credential"
    assert not server.requests


@pytest.mark.parametrize("catalog_task", ["classify", "segment"])
def test_catalog_task_conflict_stops_before_predict(certificates, monkeypatch, setup, catalog_task):
    config, image = setup
    with rig(
        certificates, monkeypatch, response(detected()), versions=[version(task=catalog_task)]
    ) as server:
        with pytest.raises(YorungeError) as error:
            api.predict(
                "owner/demo", "v1", image, task="detect", allow_unpriced=True, config=config
            )
    assert error.value.code == "model_task_mismatch"
    assert [item.path for item in server.requests] == [DETAIL, VERSIONS]


@pytest.mark.parametrize(
    "body",
    [
        detected(model_version_id="other"),
        detected(model_id="other"),
        detected(data=detected()),
        {"success": True, "data": detected(data={"success": False, "error": "synthetic"})},
        detected(predictions=[]),
        detected(predictions=[{"class_name": "leaf", "confidence": 0.5, "bbox": [1, 1, 0, 0]}]),
        detected(predictions=[{"class_name": "leaf", "confidence": False, "bbox": [0, 0, 1, 1]}]),
        detected(ext=CATALOG_KEY),
    ],
)
def test_predict_unsafe_response_preserves_uncertainty(certificates, monkeypatch, setup, body):
    config, image = setup
    with rig(certificates, monkeypatch, response(body, request_id="bad-predict")) as server:
        with pytest.raises(YorungeError) as error:
            api.predict(
                "owner/demo", "v1", image, task="detect", allow_unpriced=True, config=config
            )
    assert error.value.code == "inference_uncertain"
    assert error.value.envelope()["details"] == {"request_id": "bad-predict"}
    assert [item.path for item in server.requests] == [DETAIL, VERSIONS, PREDICT]


def test_known_detection_allows_zero_hits(certificates, monkeypatch, setup):
    config, image = setup
    with rig(
        certificates,
        monkeypatch,
        response(detected(predictions=[])),
        versions=[version(task="detect", model_id=MODEL)],
    ):
        data = api.predict(
            "owner/demo", "v1", image, task="detect", allow_unpriced=True, config=config
        ).data
    assert data.detections == ()


_JPEG = base64.b64decode(
    b"/9j/wAARCAABAAIDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtR"
    b"AAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcY"
    b"GRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJ"
    b"WWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3"
    b"+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AA"
    b"ECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNE"
    b"RUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsr"
    b"O0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9sAQwACAgICAgIDAgID"
    b"BQMDAwUGBQUFBQYIBgYGBgYICggICAgICAoKCgoKCgoKDAwMDAwMDg4ODg4PDw8PDw8PDw8P/9sAQw"
    b"ECAgIEBAQHBAQHEAsJCxAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQ"
    b"EBAQEBAQ/90ABAAB/9oADAMBAAIRAxEAPwD4u8Of8i9pf/XrB/6AK2axvDn/ACL2l/8AXrB/6AK2a+"
    b"sPlz//2Q=="
)


def test_real_jpeg_dimensions_and_terminal_boundary():
    from yorunge.application.vision import image

    parsed = image(_JPEG)
    assert (parsed.kind, parsed.width, parsed.height) == ("jpeg", 2, 1)
    with pytest.raises(YorungeError) as tail:
        image(_JPEG + b"trailing\xff\xd9")
    assert tail.value.code == "input_invalid"


def test_large_or_linked_image_does_not_start_requests(certificates, monkeypatch, setup, tmp_path):
    config, source = setup
    linked = tmp_path / "linked.png"
    linked.symlink_to(source)
    source.write_bytes(png(width=4097))
    with rig(certificates, monkeypatch, response(detected())) as server:
        with pytest.raises(YorungeError) as oversized:
            api.predict(
                "owner/demo", "v1", source, task="detect", allow_unpriced=True, config=config
            )
        with pytest.raises(YorungeError) as symlink:
            api.predict(
                "owner/demo", "v1", linked, task="detect", allow_unpriced=True, config=config
            )
    assert oversized.value.code == "input_budget_exceeded"
    assert symlink.value.code == "input_invalid"
    assert not server.requests


def test_ambiguous_vision_version_does_not_start_post(certificates, monkeypatch, setup):
    config, source = setup
    with rig(
        certificates,
        monkeypatch,
        response(detected()),
        model=detail(versions_count=2),
        versions=[version(), version(id="c6ec2fc8-f7c3-4276-ad3b-825adc8d2ba2")],
    ) as server:
        with pytest.raises(YorungeError) as error:
            api.predict(
                "owner/demo", "v1", source, task="detect", allow_unpriced=True, config=config
            )
    assert error.value.code == "model_ambiguous"
    assert [item.path for item in server.requests] == [DETAIL, VERSIONS]


def test_vision_version_with_conflicting_parent_stops_before_post(certificates, monkeypatch, setup):
    config, source = setup
    with rig(
        certificates, monkeypatch, response(detected()), versions=[version(model_id=VERSION)]
    ) as server:
        with pytest.raises(YorungeError) as error:
            api.predict(
                "owner/demo", "v1", source, task="detect", allow_unpriced=True, config=config
            )
    assert error.value.code == "invalid_response"
    assert [item.path for item in server.requests] == [DETAIL, VERSIONS]


@pytest.mark.parametrize("status", [200, 402])
def test_catalog_key_reflected_in_predict_request_id_is_removed(
    certificates, monkeypatch, setup, status
):
    config, image = setup
    reply = Reply(
        status=status,
        body=json.dumps(detected()).encode(),
        headers=(("X-Request-ID", CATALOG_KEY),),
    )
    with rig(certificates, monkeypatch, reply) as server:
        with pytest.raises(YorungeError) as error:
            api.predict(
                "owner/demo", "v1", image, task="detect", allow_unpriced=True, config=config
            )
    assert error.value.code == (
        "inference_uncertain" if status == 200 else "inference_payment_required"
    )
    assert error.value.envelope()["details"] == {"request_id": None}
    assert CATALOG_KEY not in str(error.value.envelope())
    assert [item.path for item in server.requests] == [DETAIL, VERSIONS, PREDICT]


@pytest.mark.parametrize("reflection", ["detail", "ambiguous"])
def test_predict_key_reflected_by_catalog_never_reaches_another_url_or_error(
    certificates, monkeypatch, setup, reflection
):
    config, image = setup
    matches = [version(), version(id=KEY)]
    model = detail(id=KEY, versions_count=2) if reflection == "detail" else detail(versions_count=2)
    with rig(
        certificates, monkeypatch, response(detected()), model=model, versions=matches
    ) as server:
        with pytest.raises(YorungeError) as error:
            api.predict(
                "owner/demo", "v1", image, task="detect", allow_unpriced=True, config=config
            )
    assert error.value.code == "invalid_response"
    assert KEY not in str(error.value.envelope())
    assert [item.path for item in server.requests] == (
        [DETAIL] if reflection == "detail" else [DETAIL, VERSIONS]
    )


def test_outer_detection_assertions_cannot_disagree_with_envelope_data(
    certificates, monkeypatch, setup
):
    config, image = setup
    wrapped = {"success": True, "model_id": "wrong", "task": "segment", "data": detected()}
    with rig(certificates, monkeypatch, response(wrapped)) as server:
        with pytest.raises(YorungeError) as error:
            api.predict(
                "owner/demo", "v1", image, task="detect", allow_unpriced=True, config=config
            )
    assert error.value.code == "inference_uncertain"
    assert [item.path for item in server.requests] == [DETAIL, VERSIONS, PREDICT]


@pytest.mark.parametrize(
    "idat",
    [
        b"not-zlib",
        zlib.compress(b"\x00\x00"),
        zlib.compress(b"\x05\x00\x00\x00"),
        zlib.compress(b"\x00\x00\x00\x00" + b"extra"),
    ],
)
def test_png_checks_idat_stream_dimensions_and_filter(idat):
    from yorunge.application.vision import image

    wire = (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + png_chunk(b"IDAT", idat)
        + png_chunk(b"IEND", b"")
    )
    with pytest.raises(YorungeError) as error:
        image(wire)
    assert error.value.code == "input_invalid"


def test_indexed_png_palette_cannot_exceed_bit_depth():
    from yorunge.application.vision import image

    wire = (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 1, 3, 0, 0, 0))
        + png_chunk(b"PLTE", b"\x00\x00\x00" * 3)
        + png_chunk(b"IDAT", zlib.compress(b"\x00\x00"))
        + png_chunk(b"IEND", b"")
    )
    with pytest.raises(YorungeError) as error:
        image(wire)
    assert error.value.code == "input_invalid"


def test_jpeg_rejects_empty_scan():
    from yorunge.application.vision import image

    sos = _JPEG.index(b"\xff\xda") + 2
    end = sos + int.from_bytes(_JPEG[sos : sos + 2], "big")
    with pytest.raises(YorungeError) as error:
        image(_JPEG[:end] + b"\xff\xd9")
    assert error.value.code == "input_invalid"


def test_jpeg_missing_referenced_table_is_rejected_before_network(certificates, monkeypatch, setup):
    config, source = setup
    first = _JPEG.index(b"\xff\xdb")
    length = int.from_bytes(_JPEG[first + 2 : first + 4], "big")
    shortened = _JPEG[:first] + _JPEG[first + 2 + length :]
    assert b"\xff\xdb" in shortened
    source.write_bytes(shortened)
    with rig(certificates, monkeypatch, response(detected())) as server:
        with pytest.raises(YorungeError) as error:
            api.predict(
                "owner/demo", "v1", source, task="detect", allow_unpriced=True, config=config
            )
    assert error.value.code == "input_invalid"
    assert not server.requests


@pytest.mark.parametrize("marker,offset,selector", [(0xDA, 3, 255), (0xDA, 5, 1), (0xC0, 11, 1)])
def test_jpeg_rejects_inconsistent_component_selectors_before_network(
    certificates, monkeypatch, setup, marker, offset, selector
):
    config, source = setup
    contents = bytearray(_JPEG)
    index = contents.index(bytes((0xFF, marker))) + 2 + offset
    assert contents[index] != selector
    contents[index] = selector
    source.write_bytes(contents)
    with rig(certificates, monkeypatch, response(detected())) as server:
        with pytest.raises(YorungeError) as error:
            api.predict(
                "owner/demo", "v1", source, task="detect", allow_unpriced=True, config=config
            )
    assert error.value.code == "input_invalid"
    assert not server.requests


def test_predict_uncertain_when_post_response_is_truncated(certificates, monkeypatch, setup):
    config, image = setup
    reply = Reply(
        body=json.dumps(detected()).encode(),
        truncate_at=6,
        headers=(("X-Request-ID", "short-vision"),),
    )
    with rig(certificates, monkeypatch, reply) as server:
        with pytest.raises(YorungeError) as error:
            api.predict(
                "owner/demo", "v1", image, task="detect", allow_unpriced=True, config=config
            )
    assert error.value.code == "inference_uncertain"
    assert error.value.envelope()["details"] == {"request_id": "short-vision"}
    assert [item.path for item in server.requests] == [DETAIL, VERSIONS, PREDICT]


_PREDICT_CLIENT = """
import json,resource,socket,ssl,sys,time
from pathlib import Path
from tests.fixtures.http_server import LoopbackTransport,loopback_sockets
from yorunge.adapters import vision_http
from yorunge.adapters.http_session import HttpSession
from yorunge.adapters.http_transport import HttpxTransport
from yorunge.cli import main

def peak_rss_bytes():
    if sys.platform == "darwin":
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    assert sys.platform.startswith("linux")
    # VmHWM measures this executable's address space. Linux ru_maxrss may
    # retain a peak inherited across the launcher's fork/exec boundary.
    status = Path("/proc/self/status").read_bytes()
    field = next(line.split() for line in status.splitlines() if line.startswith(b"VmHWM:"))
    assert len(field) == 3 and field[2] == b"kB"
    return int(field[1]) * 1024

ca, port, metrics, *argv = sys.argv[1:]
def transport():
    context = ssl.create_default_context(cafile=ca)
    return HttpxTransport(transport=LoopbackTransport(int(port), context))
vision_http.HttpSession = lambda: HttpSession(transport_factory=transport)
start = time.monotonic()
before = peak_rss_bytes()
with loopback_sockets(socket.socket.connect,socket.socket.connect_ex,socket.getaddrinfo):
    code = main(argv)
after = peak_rss_bytes()
Path(metrics).write_text(json.dumps({
    "before_rss_bytes": before, "after_rss_bytes": after,
    "elapsed_seconds": time.monotonic() - start,
}))
raise SystemExit(code)
"""


def test_instantiated_cli_process_image_byte_cap_and_output_race(
    certificates, monkeypatch, setup, tmp_path
):
    config, source = setup
    target = tmp_path / "result.json"
    # The largest permitted PNG raster is 16-bit RGBA. Generate its compressed
    # scanlines incrementally, so the fixture itself never allocates that raster.
    compressor = zlib.compressobj()
    zero_row = bytes(1 + IMAGE_EDGE * 8)
    compressed = b"".join(compressor.compress(zero_row) for _ in range(IMAGE_EDGE))
    compressed += compressor.flush()
    sample = (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", struct.pack(">IIBBBBB", IMAGE_EDGE, IMAGE_EDGE, 16, 6, 0, 0, 0))
        + png_chunk(b"IDAT", compressed)
        + png_chunk(b"IEND", b"")
    )
    padding = png_chunk(b"tEXt", b"comment\x00" + b"x" * (IMAGE_BYTES - len(sample) - 20))
    limit = sample[:33] + padding + sample[33:]
    assert len(limit) == IMAGE_BYTES

    def take_file(_request, _count):
        target.write_bytes(b"keep")
        return response(
            detected(image_width=IMAGE_EDGE, image_height=IMAGE_EDGE), request_id="race"
        )

    with rig(certificates, monkeypatch, take_file) as server:
        args = [
            sys.executable,
            "-c",
            _PREDICT_CLIENT,
            str(certificates[0]),
            str(server.port),
            str(tmp_path / "vision-boundary-metrics.json"),
            "inference",
            "predict",
            "--model",
            "owner/demo",
            "--version-tag",
            "v1",
            "--task",
            "detect",
            "--image",
            str(source),
            "--config",
            str(config),
            "--allow-unpriced",
            "--result-out",
            str(target),
            "--output",
            "json",
        ]
        env = {
            "PATH": os.environ["PATH"],
            "TEST_PLATFORM_CATALOG_KEY": CATALOG_KEY,
            "TEST_PLATFORM_DETECT_KEY": KEY,
        }
        source.write_bytes(limit + b"x")
        rejected = subprocess.run(args, env=env, capture_output=True, timeout=20)
        assert rejected.returncode == 2
        assert json.loads(rejected.stderr)["code"] == "input_budget_exceeded"
        assert not server.requests
        source.write_bytes(limit)
        result = subprocess.run(args, env=env, capture_output=True, timeout=20)
        assert result.returncode == 2
        assert result.stdout == b""
        assert json.loads(result.stderr)["code"] == "inference_output_conflict"
        assert target.read_bytes() == b"keep"
        assert len(server.requests[-1].body) < 1024 * 1024
        metrics = json.loads((tmp_path / "vision-boundary-metrics.json").read_bytes())
        # Absolute subprocess high-water bound. Materializing the decoded raster
        # alone would consume more than this budget even without the interpreter.
        assert 0 < metrics["after_rss_bytes"] < 128 * 1024 * 1024
        assert 0 < metrics["elapsed_seconds"] < 20
    assert [item.path for item in server.requests] == [DETAIL, VERSIONS, PREDICT]
