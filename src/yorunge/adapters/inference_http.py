"""One owned native inference exchange, including model discovery."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from typing import TypeVar

from yorunge.adapters.catalog_http import LLM, ContextLoader, read_llm_model, service_credential
from yorunge.adapters.http_session import HttpSession
from yorunge.adapters.secrets import EnvSecretReader
from yorunge.application.credentials import resolve_credential
from yorunge.application.http_transport import (
    HttpBodyCleanupFailure,
    HttpRequest,
    HttpResponseFailure,
    HttpStatusFailure,
    HttpTransport,
    checked_request_id,
)
from yorunge.application.inference import field_header
from yorunge.application.response_json import (
    JSON_LIMIT,
    literal_secret_match,
)
from yorunge.domain.credentials import ResolvedCredential, SecretValue
from yorunge.domain.errors import InferenceFailure, InferenceUncertain, YorungeError
from yorunge.domain.inference import SECONDS, LlmTask
from yorunge.domain.models import Model

T = TypeVar("T", bound=Model)
JSON_MEDIA_TYPE = "application/json"
_ENDPOINTS: dict[LlmTask, str] = {
    "chat": "chat/completions",
    "embedding": "embeddings",
    "rerank": "rerank",
}


def request_id(headers: Sequence[tuple[str, str]], secret: SecretValue) -> str | None:
    values = [value for name, value in headers if name.lower() == "x-request-id"]
    return checked_request_id(values[0], secret) if len(values) == 1 else None


@dataclass
class Dispatch:
    started: bool = False
    request_id: str | None = None

    def start(self, deadline: float) -> None:
        if time.monotonic() >= deadline:
            raise YorungeError("transport_timeout")
        self.started = True


def validate_request_values(values: Sequence[str | None], secret: SecretValue) -> None:
    if any(value is not None and literal_secret_match(value, secret.reveal()) for value in values):
        raise YorungeError("invalid_request")


@dataclass(frozen=True)
class LlmExchange:
    profile: str
    resolved: ResolvedCredential
    request: HttpRequest
    deadline: float


def prepare_llm(
    loader: ContextLoader,
    task: LlmTask,
    model_id: str,
    body: bytes,
    input_values: tuple[str | None, ...],
    *,
    accept: str = JSON_MEDIA_TYPE,
    limit: int = JSON_LIMIT,
) -> LlmExchange:
    context, profile = loader()
    resolved = resolve_credential(profile, LLM, EnvSecretReader())
    validate_request_values((context.profile, model_id, *input_values), resolved.secret)
    request = HttpRequest(
        resolved.target,
        "POST",
        _ENDPOINTS[task],
        headers=(("Content-Type", JSON_MEDIA_TYPE), ("Accept", accept)),
        content=body,
        credential=service_credential(resolved, LLM),
        service_id=LLM,
        max_bytes=limit,
    )
    return LlmExchange(context.profile, resolved, request, time.monotonic() + SECONDS)


def post_failure(
    error: YorungeError, state: Dispatch, extra_secret: SecretValue | None = None
) -> InferenceFailure:
    if isinstance(error, HttpResponseFailure):
        state.request_id = checked_request_id(error.request_id, extra_secret)
    if isinstance(error, HttpStatusFailure):
        if error.status_code == 402:
            return InferenceFailure("inference_payment_required", state.request_id)
        if error.status_code == 422:
            return InferenceFailure("invalid_request", state.request_id)
        if error.status_code in (400, 401, 403, 404, 429):
            return InferenceFailure(error.code, state.request_id)
    return InferenceUncertain(state.request_id)


async def read_json(
    transport: HttpTransport,
    request: HttpRequest,
    deadline: float,
    secret: SecretValue,
    decode: Callable[[bytes, Sequence[tuple[str, str]]], T],
    state: Dispatch,
    *,
    extra_secret: SecretValue | None = None,
) -> T:
    state.start(deadline)
    result: T | None = None
    try:
        async with transport.open(request, deadline=deadline) as response:
            headers = response.headers
            state.request_id = checked_request_id(request_id(headers, secret), extra_secret)
            content_type = field_header(headers, "content-type", secret)
            if (
                response.status_code != 200
                or content_type is None
                or content_type.split(";", 1)[0].strip().lower() != JSON_MEDIA_TYPE
            ):
                raise YorungeError("invalid_response")
            content = bytearray()
            with suppress(HttpBodyCleanupFailure):
                async for part in response.chunks():
                    if len(content) + len(part) > JSON_LIMIT:
                        raise YorungeError("invalid_response")
                    content.extend(part)
            result = decode(bytes(content), headers)
        return result
    except YorungeError as error:
        if result is not None and error.code == "transport_failed":
            # The body and its identity were verified before response cleanup failed.
            return result
        failure = post_failure(error, state, extra_secret)
    raise failure


def run_llm(
    loader: ContextLoader,
    task: LlmTask,
    model_id: str,
    body: bytes,
    decode: Callable[[bytes, Sequence[tuple[str, str]], SecretValue, str, str], T],
    *,
    input_values: tuple[str | None, ...],
) -> T:
    state = Dispatch()
    result: T | None = None
    try:
        with HttpSession() as session:
            llm = prepare_llm(loader, task, model_id, body, input_values)

            async def exchange(transport: HttpTransport) -> T:
                await read_llm_model(transport, llm.resolved, llm.deadline, model_id, task)
                return await read_json(
                    transport,
                    llm.request,
                    llm.deadline,
                    llm.resolved.secret,
                    lambda data, headers: decode(
                        data, headers, llm.resolved.secret, model_id, llm.profile
                    ),
                    state,
                )

            result = session.call(exchange)
    except KeyboardInterrupt:
        if state.started:
            raise InferenceFailure("inference_cancelled", state.request_id) from None
        raise
    except YorungeError as error:
        if result is None or error.code != "transport_failed":
            if not state.started or isinstance(error, InferenceFailure):
                raise
            raise InferenceUncertain(state.request_id) from None
    assert result is not None
    return result
