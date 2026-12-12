"""Bounded byte framing and validation of the EVREN chat SSE protocol."""

from __future__ import annotations

import re
from codecs import BOM_UTF8
from collections.abc import Iterator, Sequence

from yorunge.application.http_transport import checked_request_id
from yorunge.application.inference import (
    field_header,
    model,
    object_value,
    payload,
    usage,
)
from yorunge.application.response_json import literal_secret_match
from yorunge.domain.credentials import SecretValue
from yorunge.domain.errors import YorungeError
from yorunge.domain.inference import TEXT_LIMIT, ChatResult, FinishReason, Usage, utf8_text

SSE_LIMIT = 2 * 1024 * 1024
SSE_FRAME_LIMIT = 64 * 1024
SSE_FRAMES = 8192
_LINE_END = re.compile(rb"\r\n?|\n")


class SseFrames:
    """Decode frame boundaries without carrying unbounded lines or waiting for EOF."""

    def __init__(self, secret: SecretValue) -> None:
        self.secret = secret.reveal()
        self.line = bytearray()
        self.data: list[bytes] = []
        self.frame_bytes = 0
        self.frames = 0
        self.total = 0
        self.after_cr = False
        self.skip_lf = False
        self._first_line = True

    def feed(self, chunk: bytes) -> Iterator[bytes]:
        self.total += len(chunk)
        if self.total > SSE_LIMIT:
            raise YorungeError("invalid_response")
        start = 0
        if self.skip_lf and chunk:
            start = int(chunk.startswith(b"\n"))
            self.skip_lf = False
        if self.after_cr and chunk:
            start = int(chunk.startswith(b"\n"))
            self.after_cr = False
            frame = self._complete_line(1 + start)
            if frame is not None:
                yield frame
        for ending in _LINE_END.finditer(chunk, start):
            self._append(chunk[start : ending.start()])
            start = ending.end()
            if start == len(chunk) and ending.group() == b"\r":
                if self.line:
                    self.after_cr = True
                    break
                # A blank terminator ends the frame regardless of an optional later LF.
                self.skip_lf = True
            frame = self._complete_line(len(ending.group()))
            if frame is not None:
                yield frame
        self._append(chunk[start:])

    def _complete_line(self, delimiter: int) -> bytes | None:
        line = bytes(self.line)
        self.line.clear()
        if self._first_line:
            self._first_line = False
            if line.startswith(BOM_UTF8):
                line = line[len(BOM_UTF8) :]
                delimiter += len(BOM_UTF8)
        return self._line(line, delimiter)

    def _append(self, piece: bytes) -> None:
        if self.frame_bytes + len(self.line) + len(piece) > SSE_FRAME_LIMIT:
            raise YorungeError("invalid_response")
        self.line.extend(piece)

    def _line(self, line: bytes, delimiter: int) -> bytes | None:
        if not line:
            self.frames += 1
            if self.frames > SSE_FRAMES:
                raise YorungeError("invalid_response")
            frame = b"\n".join(self.data) if self.data else None
            self.frame_bytes = 0
            self.data.clear()
            return frame
        self.frame_bytes += len(line) + delimiter
        if self.frame_bytes > SSE_FRAME_LIMIT:
            raise YorungeError("invalid_response")
        try:
            decoded = line.decode("utf-8", "strict")
        except UnicodeError:
            raise YorungeError("invalid_response") from None
        name, _, value = line.partition(b":")
        value = value.removeprefix(b" ")
        if name == b"data":
            self.data.append(value)
        elif literal_secret_match(decoded, self.secret) or literal_secret_match(
            value.decode("utf-8"), self.secret
        ):
            raise YorungeError("invalid_response")
        elif name == b"event" and value not in (b"", b"message"):
            raise YorungeError("invalid_response")
        return None

    def finish(self) -> bytes | None:
        frame = self._complete_line(1) if self.after_cr else None
        self.after_cr = False
        if self.line or self.frame_bytes:
            raise YorungeError("invalid_response")
        return frame


class DeltaGuard:
    """Release complete safe prefixes and hold a possible credential across records."""

    def __init__(self, secret: SecretValue) -> None:
        self.secret = secret.reveal()
        self.pending = ""
        self.matched = 0
        self.short = len(self.secret.encode("utf-8")) < 8
        self.short_prefix = True
        self.failure = [0] * len(self.secret)
        prefix = 0
        for index in range(1, len(self.secret)):
            prefix = self._advance(prefix, self.secret[index])
            self.failure[index] = prefix

    def _advance(self, prefix: int, char: str) -> int:
        while prefix and self.secret[prefix] != char:
            prefix = self.failure[prefix - 1]
        return prefix + int(self.secret[prefix] == char)

    def feed(self, delta: str) -> str:
        combined = self.pending + delta
        if self.short:
            if self.short_prefix and self.secret.startswith(combined):
                self.pending = combined
                return ""
            self.short_prefix = False
            self.pending = ""
            return combined
        for char in delta:
            self.matched = self._advance(self.matched, char)
            if self.matched == len(self.secret):
                raise YorungeError("invalid_response")
        end = len(combined) - self.matched
        self.pending = combined[end:]
        return combined[:end]

    def finish(self) -> str:
        if self.pending == self.secret:
            raise YorungeError("invalid_response")
        final, self.pending = self.pending, ""
        return final


class ChatSse:
    def __init__(
        self,
        model_id: str,
        profile: str,
        headers: Sequence[tuple[str, str]],
        secret: SecretValue,
    ) -> None:
        self.model_id, self.profile, self.secret = model_id, profile, secret
        header_id = field_header(headers, "x-request-id", secret)
        self.request_id = checked_request_id(header_id)
        if header_id is not None and self.request_id is None:
            raise YorungeError("invalid_response")
        if field_header(headers, "x-evren-routed-model", secret) not in (None, model_id):
            raise YorungeError("invalid_response")
        self.guard = DeltaGuard(secret)
        self.done = False
        self.finish_reason: FinishReason | None = None
        self.ticket: str | None = None
        self.usage: Usage | None = None
        self.parts: list[str] = []
        self.size = 0

    def accept(self, frame: bytes) -> str:
        if self.done:
            raise YorungeError("invalid_response")
        if frame == b"[DONE]":
            if self.finish_reason is None:
                raise YorungeError("stream_interrupted")
            self.done = True
            return ""
        item = payload(frame, self.secret)
        if item.get("model") != self.model_id:
            raise YorungeError("invalid_response")
        ticket = item.get("id")
        if ticket is not None:
            if (
                type(ticket) is not str
                or checked_request_id(ticket) is None
                or self.ticket not in (None, ticket)
            ):
                raise YorungeError("invalid_response")
            self.ticket = ticket
        observed_usage = usage(item.get("usage"))
        if observed_usage is not None:
            if self.usage is not None and self.usage != observed_usage:
                raise YorungeError("invalid_response")
            self.usage = observed_usage
        choices = item.get("choices")
        if choices == [] and observed_usage is not None:
            if self.finish_reason is None:
                raise YorungeError("invalid_response")
            return ""
        if self.finish_reason is not None or type(choices) is not list or len(choices) != 1:
            raise YorungeError("invalid_response")
        choice = object_value(choices[0])
        if type(choice.get("index")) is not int or choice["index"] != 0:
            raise YorungeError("invalid_response")
        finish = choice.get("finish_reason")
        if finish is not None:
            if finish == "stop":
                self.finish_reason = "stop"
            elif finish == "length":
                self.finish_reason = "length"
            else:
                raise YorungeError("invalid_response")
        delta = object_value(choice.get("delta"))
        if (
            delta.get("role") not in (None, "assistant")
            or delta.get("tool_calls") not in (None, [])
            or delta.get("function_call") is not None
            or delta.get("refusal") is not None
        ):
            raise YorungeError("invalid_response")
        content = delta.get("content")
        if content is None:
            return ""
        if type(content) is not str or "\x00" in content:
            raise YorungeError("invalid_response")
        self.size += len(content.encode("utf-8"))
        if self.size > TEXT_LIMIT:
            raise YorungeError("invalid_response")
        if content:
            self.parts.append(content)
        return self.guard.feed(content)

    def finish(self) -> tuple[ChatResult, str]:
        if not self.done:
            raise YorungeError("stream_interrupted")
        tail = self.guard.finish()
        result = model(
            ChatResult,
            {
                "model_id": self.model_id,
                "profile": self.profile,
                "request_id": self.request_id,
                "completion_id": self.ticket,
                "usage": self.usage,
                "content": utf8_text("".join(self.parts), TEXT_LIMIT, response=True),
                "finish_reason": self.finish_reason,
            },
        )
        return result, tail
