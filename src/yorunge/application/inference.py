"""Wire validation for the native inference endpoint consumers."""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from decimal import Decimal
from typing import TypeVar, cast

from pydantic import BaseModel, ValidationError

from yorunge.application.response_json import (
    check_response_secrets,
    literal_secret_match,
    parse_json,
    scan_for_secret,
)
from yorunge.domain.credentials import SecretValue
from yorunge.domain.errors import YorungeError
from yorunge.domain.inference import (
    EMBED_DIMENSION_LIMIT,
    INPUT_LIMIT,
    TEXT_LIMIT,
    ChatResult,
    EmbeddingResult,
    RerankResult,
    Usage,
    require_max_tokens,
    utf8_text,
    visible_text,
)

T = TypeVar("T", bound=BaseModel)


def encode_request(fields: dict[str, object]) -> bytes:
    try:
        body = json.dumps(
            fields, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).encode()
    except (UnicodeError, ValueError):
        raise YorungeError("invalid_request") from None
    if len(body) > INPUT_LIMIT:
        raise YorungeError("invalid_request")
    return body


def chat_request(model_id: str, prompt: str, max_tokens: int, *, stream: bool = False) -> bytes:
    text = utf8_text(prompt, INPUT_LIMIT)
    require_max_tokens(max_tokens)
    fields: dict[str, object] = {
        "model": model_id,
        "messages": [{"role": "user", "content": text}],
        "max_tokens": max_tokens,
        "stream": stream,
        "evren_tools": False,
    }
    if stream:
        fields["stream_options"] = {"include_usage": True}
    return encode_request(fields)


def object_value(value: object) -> dict[str, object]:
    if type(value) is not dict:
        raise YorungeError("invalid_response")
    return cast(dict[str, object], value)


def payload(data: bytes, secret: SecretValue, *, exact_decimals: bool = False) -> dict[str, object]:
    value = parse_json(data, exact_decimals=exact_decimals)
    scan_for_secret(value, secret)
    item = object_value(value)
    if item.get("error") is not None or ("success" in item and item["success"] is not True):
        raise YorungeError("invalid_response")
    return item


def field_header(headers: Sequence[tuple[str, str]], field: str, secret: SecretValue) -> str | None:
    values = [value for name, value in headers if name.lower() == field]
    if not values:
        return None
    if len(values) != 1 or literal_secret_match(values[0], secret.reveal()):
        raise YorungeError("invalid_response")
    return values[0]


def model(kind: type[T], data: object) -> T:
    try:
        return kind.model_validate(data, strict=True)
    except ValidationError:
        raise YorungeError("invalid_response") from None


def usage(value: object) -> Usage | None:
    if value is None:
        return None
    item = object_value(value)
    result = model(Usage, {name: item.get(name) for name in Usage.model_fields})
    prompt, completion, total = result.prompt_tokens, result.completion_tokens, result.total_tokens
    if total is not None:
        subtotal = (prompt or 0) + (completion or 0)
        if subtotal > total or (
            prompt is not None and completion is not None and subtotal != total
        ):
            raise YorungeError("invalid_response")
    return result if any(part is not None for part in (prompt, completion, total)) else None


def chat_result(
    data: bytes,
    headers: Sequence[tuple[str, str]],
    secret: SecretValue,
    model_id: str,
    profile: str,
) -> ChatResult:
    item = payload(data, secret)
    route = field_header(headers, "x-evren-routed-model", secret)
    choices = item.get("choices")
    if (
        item.get("model") != model_id
        or route not in (None, model_id)
        or type(choices) is not list
        or len(choices) != 1
    ):
        raise YorungeError("invalid_response")
    choice = object_value(choices[0])
    message = object_value(choice.get("message"))
    if (
        type(choice.get("index")) is not int
        or choice["index"] != 0
        or message.get("role") != "assistant"
        or message.get("tool_calls") not in (None, [])
        or message.get("function_call") is not None
        or message.get("refusal") is not None
    ):
        raise YorungeError("invalid_response")
    content = utf8_text(message.get("content"), TEXT_LIMIT, response=True)
    # Verify both the returned content and the content after terminal sanitization.
    if literal_secret_match(visible_text(content), secret.reveal()):
        raise YorungeError("invalid_response")
    result = model(
        ChatResult,
        {
            "model_id": model_id,
            "profile": profile,
            "request_id": field_header(headers, "x-request-id", secret),
            "completion_id": item.get("id"),
            "usage": usage(item.get("usage")),
            "content": content,
            "finish_reason": choice.get("finish_reason"),
        },
    )
    check_response_secrets(result, (secret,))
    return result


def _indexed_rows(value: object, count: int) -> list[dict[str, object]]:
    if type(value) is not list or len(value) != count:
        raise YorungeError("invalid_response")
    by_index: dict[int, dict[str, object]] = {}
    for raw in value:
        record = object_value(raw)
        index = record.get("index")
        if type(index) is not int or not 0 <= index < count or index in by_index:
            raise YorungeError("invalid_response")
        by_index[index] = record
    return [by_index[index] for index in range(count)]


def _number(value: object) -> float:
    if type(value) is not int and type(value) is not float and type(value) is not Decimal:
        raise YorungeError("invalid_response")
    try:
        parsed = float(value)
    except OverflowError:
        raise YorungeError("invalid_response") from None
    if not math.isfinite(parsed):
        raise YorungeError("invalid_response")
    return parsed


def _result_metadata(
    item: dict[str, object],
    headers: Sequence[tuple[str, str]],
    secret: SecretValue,
    model_id: str,
    profile: str,
) -> dict[str, object]:
    if ("model" in item and item.get("model") != model_id) or field_header(
        headers, "x-evren-routed-model", secret
    ) not in (None, model_id):
        raise YorungeError("invalid_response")
    return {
        "model_id": model_id,
        "profile": profile,
        "request_id": field_header(headers, "x-request-id", secret),
        "usage": usage(item.get("usage")),
    }


def embedding_result(
    data: bytes,
    headers: Sequence[tuple[str, str]],
    secret: SecretValue,
    model_id: str,
    profile: str,
    *,
    count: int,
) -> EmbeddingResult:
    item = payload(data, secret)
    meta = _result_metadata(item, headers, secret, model_id, profile)
    vectors = []
    dimension = None
    for index, row in enumerate(_indexed_rows(item.get("data"), count)):
        values = row.get("embedding")
        if type(values) is not list or not 1 <= len(values) <= EMBED_DIMENSION_LIMIT:
            raise YorungeError("invalid_response")
        if dimension is not None and len(values) != dimension:
            raise YorungeError("invalid_response")
        dimension = len(values)
        vectors.append({"index": index, "values": tuple(_number(value) for value in values)})
    result = model(EmbeddingResult, {**meta, "dimension": dimension, "vectors": tuple(vectors)})
    check_response_secrets(result, (secret,))
    return result


def rerank_result(
    data: bytes,
    headers: Sequence[tuple[str, str]],
    secret: SecretValue,
    model_id: str,
    profile: str,
    *,
    count: int,
    top_n: int,
) -> RerankResult:
    item = payload(data, secret, exact_decimals=True)
    meta = _result_metadata(item, headers, secret, model_id, profile)
    scores: list[tuple[int, int | Decimal, float]] = []
    for index, row in enumerate(_indexed_rows(item.get("results"), count)):
        score = row.get("relevance_score")
        if type(score) is not int and type(score) is not Decimal:
            raise YorungeError("invalid_response")
        scores.append((index, score, _number(score)))
    # The upstream score decides order before float conversion. Stable sort retains input
    # index order for truly equal scores, including values spelled as int versus decimal.
    scores.sort(key=lambda entry: entry[1], reverse=True)
    result = model(
        RerankResult,
        {
            **meta,
            "documents_scored": count,
            "results": tuple(
                {"index": index, "score": score} for index, _, score in scores[:top_n]
            ),
        },
    )
    check_response_secrets(result, (secret,))
    return result
