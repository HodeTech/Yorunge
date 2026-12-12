"""Results and limits for native, one-request inference."""

from __future__ import annotations

import unicodedata
from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from yorunge.domain.catalog import plain_identifier
from yorunge.domain.errors import ErrorCode, YorungeError
from yorunge.domain.models import Model

INPUT_LIMIT = 64 * 1024
TEXT_LIMIT = 128 * 1024
MAX_TOKENS = 4096
EMBED_INPUT_LIMIT = 12
EMBED_DIMENSION_LIMIT = 4096
RERANK_DOCUMENT_LIMIT = 64
SECONDS = 30.0
LlmTask = Literal["chat", "embedding", "rerank"]
FinishReason = Literal["stop", "length"]
Counter = Annotated[int, Field(ge=0, le=2**53 - 1)]
ResponseId = Annotated[str, Field(min_length=1, max_length=256), AfterValidator(plain_identifier)]


class Usage(Model):
    prompt_tokens: Counter | None
    completion_tokens: Counter | None
    total_tokens: Counter | None


class InferenceMetadata(Model):
    profile: str
    model_id: ResponseId
    request_id: ResponseId | None
    usage: Usage | None


class ChatResult(InferenceMetadata):
    completion_id: ResponseId | None
    content: str = Field(repr=False)
    finish_reason: FinishReason


class EmbeddingVector(Model):
    index: Annotated[int, Field(ge=0, lt=EMBED_INPUT_LIMIT)]
    values: tuple[float, ...] = Field(min_length=1, max_length=EMBED_DIMENSION_LIMIT, repr=False)


class EmbeddingResult(InferenceMetadata):
    dimension: Annotated[int, Field(ge=1, le=EMBED_DIMENSION_LIMIT)]
    vectors: tuple[EmbeddingVector, ...] = Field(min_length=1, max_length=EMBED_INPUT_LIMIT)


class RankedDocument(Model):
    index: Annotated[int, Field(ge=0, lt=RERANK_DOCUMENT_LIMIT)]
    score: float


class RerankResult(InferenceMetadata):
    documents_scored: Annotated[int, Field(ge=1, le=RERANK_DOCUMENT_LIMIT)]
    results: tuple[RankedDocument, ...] = Field(min_length=1, max_length=RERANK_DOCUMENT_LIMIT)


def text_batch(values: object, maximum: int) -> tuple[str, ...]:
    if (type(values) is not list and type(values) is not tuple) or not 1 <= len(values) <= maximum:
        raise YorungeError("invalid_request")
    texts = tuple(utf8_text(value, INPUT_LIMIT) for value in values)
    if sum(len(value.encode("utf-8")) for value in texts) > INPUT_LIMIT:
        raise YorungeError("invalid_request")
    return texts


def require_top_n(top_n: int, count: int) -> None:
    if type(top_n) is not int or not 1 <= top_n <= count:
        raise YorungeError("invalid_request")


def require_approval(allowed: bool) -> None:
    if allowed is not True:
        raise YorungeError("approval_required")


def require_max_tokens(max_tokens: int) -> None:
    if type(max_tokens) is not int or not 1 <= max_tokens <= MAX_TOKENS:
        raise YorungeError("invalid_request")


def utf8_text(value: object, limit: int, *, response: bool = False) -> str:
    code: ErrorCode = "invalid_response" if response else "invalid_request"
    if type(value) is not str or len(value) > limit or not value.strip() or "\x00" in value:
        raise YorungeError(code)
    try:
        size = len(value.encode("utf-8"))
    except UnicodeError:
        raise YorungeError(code) from None
    if size > limit:
        raise YorungeError(code)
    return value


def visible_text(value: str) -> str:
    """Keep normal Unicode text and line breaks, with no terminal control characters."""
    return "".join(
        ch if ch in "\n\t" or unicodedata.category(ch) not in ("Cc", "Cf") else "\ufffd"
        for ch in value
    )
