"""The closed v2 chat stream, separate from the v1 records."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, field_validator, model_validator

from yorunge.domain.errors import ErrorCode, InferenceFailure, YorungeError
from yorunge.domain.inference import TEXT_LIMIT, ChatResult, ResponseId
from yorunge.domain.models import Model, Result
from yorunge.domain.state import canonical_uuid


class ChatEventMeta(Model):
    schema_version: Literal[2] = 2
    stream_id: str
    sequence: Annotated[int, Field(ge=1, le=2**63 - 1)]
    operation_id: None = None

    @field_validator("stream_id")
    @classmethod
    def stream_uuid(cls, value: str) -> str:
        return canonical_uuid(value)


class ChatDelta(Model):
    content: Annotated[str, Field(min_length=1, max_length=TEXT_LIMIT)] = Field(repr=False)

    @field_validator("content")
    @classmethod
    def bounded_content(cls, value: str) -> str:
        if "\x00" in value or len(value.encode("utf-8", "strict")) > TEXT_LIMIT:
            raise ValueError("invalid chat delta text")
        return value


class ChatDeltaEvent(ChatEventMeta):
    event: Literal["delta"] = "delta"
    payload: ChatDelta


class ChatResultEvent(ChatEventMeta):
    event: Literal["result"] = "result"
    payload: Result[ChatResult]


class ChatErrorDetails(Model):
    request_id: ResponseId | None


class ChatErrorPayload(Model):
    schema_version: Literal[1] = 1
    code: ErrorCode
    message: str
    operation_id: None = None
    retryable: Literal[False] = False
    details: ChatErrorDetails

    @model_validator(mode="after")
    def safe_message(self) -> ChatErrorPayload:
        error = self.error()
        object.__setattr__(self, "message", error.message)
        return self

    def error(self) -> InferenceFailure:
        return InferenceFailure(self.code, self.details.request_id)


class ChatErrorEvent(ChatEventMeta):
    event: Literal["error"] = "error"
    payload: ChatErrorPayload


ChatStreamEvent = Annotated[
    ChatDeltaEvent | ChatResultEvent | ChatErrorEvent, Field(discriminator="event")
]
CHAT_EVENT: TypeAdapter[ChatStreamEvent] = TypeAdapter(ChatStreamEvent)  # type: ignore[arg-type]


def chat_error_event(error: YorungeError, stream_id: str, sequence: int) -> ChatErrorEvent:
    identifier = error.request_id if isinstance(error, InferenceFailure) else None
    return ChatErrorEvent(
        stream_id=stream_id,
        sequence=sequence,
        payload=ChatErrorPayload(
            code=error.code,
            message=error.message,
            details=ChatErrorDetails(request_id=identifier),
        ),
    )
