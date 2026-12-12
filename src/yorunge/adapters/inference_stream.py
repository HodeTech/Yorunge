"""An owned, pull-based chat stream and its single terminal event."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from yorunge.adapters.catalog_http import ContextLoader, read_llm_model
from yorunge.adapters.http_transport import HttpxTransport
from yorunge.adapters.inference_files import result_writer
from yorunge.adapters.inference_http import Dispatch, post_failure, prepare_llm, request_id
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


@dataclass(frozen=True)
class ChatStream:
    _events: AsyncIterator[ChatStreamEvent]
    _state: Dispatch
    stream_id: str
    _owner: asyncio.Task[object] | None

    def __aiter__(self) -> ChatStream:
        return self

    async def __anext__(self) -> ChatStreamEvent:
        if asyncio.current_task() is not self._owner:
            raise YorungeError("invalid_request")
        return await anext(self._events)

    @property
    def request_id(self) -> str | None:
        return self._state.request_id

    @property
    def post_started(self) -> bool:
        return self._state.started


@asynccontextmanager
async def open_chat_stream(
    loader: ContextLoader,
    model_id: str,
    prompt: str,
    body: bytes,
    result_out: Path | None,
) -> AsyncIterator[ChatStream]:
    state = Dispatch()
    stream_id = str(uuid4())
    iterator = _events(loader, model_id, prompt, body, result_out, state, stream_id)
    async with aclosing(iterator):
        yield ChatStream(iterator, state, stream_id, asyncio.current_task())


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
            async with HttpxTransport() as transport:
                await read_llm_model(transport, llm.resolved, llm.deadline, model_id, "chat")
                frames = SseFrames()
                state.start(llm.deadline)
                try:
                    async with transport.open(llm.request, deadline=llm.deadline) as response:
                        state.request_id = request_id(response.headers, secret)
                        media = field_header(response.headers, "content-type", secret)
                        if (
                            response.status_code != 200
                            or media is None
                            or media.split(";", 1)[0].strip().lower() != "text/event-stream"
                        ):
                            raise YorungeError("invalid_response")
                        decoder = ChatSse(model_id, llm.profile, response.headers, secret)
                        async for chunk in response.chunks():
                            for frame in frames.feed(chunk):
                                part = decoder.accept(frame)
                                if part:
                                    yield ChatDeltaEvent(
                                        stream_id=stream_id,
                                        sequence=sequence,
                                        payload=ChatDelta(content=part),
                                    )
                                    sequence += 1
                        frames.finish()
                        candidate, tail = decoder.finish()
                        check_response_secrets(candidate, (secret,))
                except YorungeError as error:
                    if error.code == "stream_interrupted" or (
                        error.code == "transport_failed" and sequence > 1
                    ):
                        raise InferenceFailure("stream_interrupted", state.request_id) from None
                    raise post_failure(error, state) from None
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
