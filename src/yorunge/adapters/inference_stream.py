"""An owned, pull-based chat stream and its single terminal event."""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import AbstractAsyncContextManager, suppress
from pathlib import Path
from types import TracebackType
from uuid import uuid4

from yorunge.adapters.catalog_http import ContextLoader, read_llm_model
from yorunge.adapters.http_transport import HttpxTransport
from yorunge.adapters.inference_files import result_writer
from yorunge.adapters.inference_http import Dispatch, post_failure, prepare_llm, request_id
from yorunge.application.http_transport import HttpBodyCleanupFailure
from yorunge.application.inference import field_header
from yorunge.application.inference_stream import SSE_LIMIT, ChatSse, SseFrames
from yorunge.application.response_json import check_response_secrets
from yorunge.domain.errors import InferenceFailure, InferenceUncertain, YorungeError
from yorunge.domain.inference import ChatResult
from yorunge.domain.inference_events import (
    ChatDelta,
    ChatDeltaEvent,
    ChatResultEvent,
    ChatStreamEvent,
    chat_error_event,
)
from yorunge.domain.models import Result
from yorunge.domain.wire_limits import JSON_LIMIT


class ChatStream(AbstractAsyncContextManager["ChatStream"], AsyncIterator[ChatStreamEvent]):
    def __init__(
        self, events: AsyncGenerator[ChatStreamEvent], state: Dispatch, stream_id: str
    ) -> None:
        self._events, self._state, self.stream_id = events, state, stream_id
        self._owner: asyncio.Task[object] | None = None
        self._pid = os.getpid()
        self._closed = False

    async def __aenter__(self) -> ChatStream:
        if self._owner is not None or self._closed or self._pid != os.getpid():
            raise YorungeError("invalid_request")
        self._owner = asyncio.current_task()
        return self

    def _require_owner(self) -> None:
        if (
            self._closed
            or self._owner is None
            or self._owner is not asyncio.current_task()
            or self._pid != os.getpid()
        ):
            raise YorungeError("invalid_request")

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._require_owner()
        self._closed = True
        await self._events.aclose()

    def __aiter__(self) -> ChatStream:
        return self

    async def __anext__(self) -> ChatStreamEvent:
        self._require_owner()
        return await anext(self._events)

    @property
    def request_id(self) -> str | None:
        return self._state.request_id

    @property
    def post_started(self) -> bool:
        return self._state.started


def open_chat_stream(
    loader: ContextLoader,
    model_id: str,
    prompt: str,
    body: bytes,
    result_out: Path | None,
) -> ChatStream:
    state = Dispatch()
    stream_id = str(uuid4())
    iterator = _events(loader, model_id, prompt, body, result_out, state, stream_id)
    return ChatStream(iterator, state, stream_id)


async def _events(
    loader: ContextLoader,
    model_id: str,
    prompt: str,
    body: bytes,
    result_out: Path | None,
    state: Dispatch,
    stream_id: str,
) -> AsyncGenerator[ChatStreamEvent]:
    sequence = 1
    data: ChatResult | None = None
    try:
        with result_writer(result_out) as writer:
            llm = prepare_llm(
                loader,
                "chat",
                model_id,
                body,
                (prompt, str(result_out) if result_out is not None else None),
                accept="text/event-stream",
                limit=SSE_LIMIT,
            )
            secret = llm.resolved.secret
            candidate: ChatResult | None = None
            tail = ""
            try:
                async with HttpxTransport() as transport:
                    await read_llm_model(transport, llm.resolved, llm.deadline, model_id, "chat")
                    frames = SseFrames(secret)
                    seen_frame = False
                    state.start(llm.deadline)
                    try:
                        async with transport.open_pull(
                            llm.request, deadline=llm.deadline
                        ) as response:
                            state.request_id = request_id(response.headers, secret)
                            media = field_header(response.headers, "content-type", secret)
                            if (
                                response.status_code != 200
                                or media is None
                                or media.split(";", 1)[0].strip().lower() != "text/event-stream"
                            ):
                                raise YorungeError("invalid_response")
                            decoder = ChatSse(model_id, llm.profile, response.headers, secret)
                            with suppress(HttpBodyCleanupFailure):
                                async for chunk in response.chunks():
                                    for frame in frames.feed(chunk):
                                        if time.monotonic() >= llm.deadline:
                                            raise YorungeError("transport_timeout")
                                        part = decoder.accept(frame)
                                        if time.monotonic() >= llm.deadline:
                                            raise YorungeError("transport_timeout")
                                        seen_frame = True
                                        if part:
                                            yield ChatDeltaEvent(
                                                stream_id=stream_id,
                                                sequence=sequence,
                                                payload=ChatDelta(content=part),
                                            )
                                            sequence += 1
                            if time.monotonic() >= llm.deadline:
                                raise YorungeError("transport_timeout")
                            final_frame = frames.finish()
                            if final_frame is not None:
                                decoder.accept(final_frame)
                            decoded, tail = decoder.finish()
                            check_response_secrets(decoded, (secret,))
                            candidate = decoded
                    except YorungeError as error:
                        if candidate is None or error.code != "transport_failed":
                            if error.code == "stream_interrupted" or (
                                error.code == "transport_failed"
                                and seen_frame
                                and not frames.line
                                and not frames.frame_bytes
                            ):
                                raise InferenceFailure(
                                    "stream_interrupted", state.request_id
                                ) from None
                            raise post_failure(error, state) from None
            except YorungeError as error:
                if candidate is None or error.code != "transport_failed":
                    raise
            assert candidate is not None
            data = candidate
            result = Result[ChatResult](data=data)
            encoded = result.model_dump_json().encode("utf-8") + b"\n"
            if len(encoded) > JSON_LIMIT:
                raise YorungeError("inference_output_failed")
            if writer is not None:
                writer.publish_bytes(encoded)
        if tail:
            yield ChatDeltaEvent(
                stream_id=stream_id, sequence=sequence, payload=ChatDelta(content=tail)
            )
            sequence += 1
        yield ChatResultEvent(stream_id=stream_id, sequence=sequence, payload=result)
    except YorungeError as cause:
        failure = cause
        if not isinstance(cause, InferenceFailure):
            if data is not None:
                code = (
                    "inference_output_conflict"
                    if cause.code == "inference_output_exists"
                    else cause.code
                )
                failure = InferenceFailure(code, data.request_id)
            elif state.started:
                failure = InferenceUncertain(state.request_id)
        if sequence == 1:
            raise failure from None
        yield chat_error_event(failure, stream_id, sequence)
