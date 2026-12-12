"""One owned native inference exchange, including model discovery."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar

from yorunge.adapters.catalog_http import LLM, ContextLoader, read_llm_model, service_credential
from yorunge.adapters.http_session import HttpSession
from yorunge.adapters.secrets import EnvSecretReader
from yorunge.application.credentials import resolve_credential
from yorunge.application.http_transport import (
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
from yorunge.domain.credentials import SecretValue
from yorunge.domain.errors import InferenceFailure, InferenceUncertain, YorungeError
from yorunge.domain.inference import SECONDS, LlmTask
from yorunge.domain.models import Model

T = TypeVar("T", bound=Model)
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


async def read_json(
    transport: HttpTransport,
    request: HttpRequest,
    deadline: float,
    secret: SecretValue,
    decode: Callable[[bytes, Sequence[tuple[str, str]]], T],
    state: Dispatch,
) -> T:
    state.start(deadline)
    try:
        async with transport.open(request, deadline=deadline) as response:
            headers = response.headers
            state.request_id = request_id(headers, secret)
            content_type = field_header(headers, "content-type", secret)
            if (
                response.status_code != 200
                or content_type is None
                or content_type.split(";", 1)[0].strip().lower() != "application/json"
            ):
                raise YorungeError("invalid_response")
            content = bytearray()
            async for part in response.chunks():
                if len(content) + len(part) > JSON_LIMIT:
                    raise YorungeError("invalid_response")
                content.extend(part)
            return decode(bytes(content), headers)
    except HttpStatusFailure as error:
        state.request_id = error.request_id
        if error.status_code == 402:
            raise InferenceFailure("inference_payment_required", state.request_id) from None
        if error.status_code == 422:
            raise InferenceFailure("invalid_request", state.request_id) from None
        if error.status_code in (400, 401, 403, 404, 429):
            raise InferenceFailure(error.code, state.request_id) from None
    except HttpResponseFailure as error:
        state.request_id = error.request_id
    except YorungeError:
        pass
    raise InferenceUncertain(state.request_id) from None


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
            context, profile = loader()
            resolved = resolve_credential(profile, LLM, EnvSecretReader())
            validate_request_values((context.profile, model_id, *input_values), resolved.secret)
            request = HttpRequest(
                resolved.target,
                "POST",
                _ENDPOINTS[task],
                headers=(("Content-Type", "application/json"), ("Accept", "application/json")),
                content=body,
                credential=service_credential(resolved, LLM),
                service_id=LLM,
            )
            deadline = time.monotonic() + SECONDS

            async def exchange(transport: HttpTransport) -> T:
                await read_llm_model(transport, resolved, deadline, model_id, task)
                return await read_json(
                    transport,
                    request,
                    deadline,
                    resolved.secret,
                    lambda data, headers: decode(
                        data, headers, resolved.secret, model_id, context.profile
                    ),
                    state,
                )

            result = session.call(exchange)
    except KeyboardInterrupt:
        if state.started:
            raise InferenceFailure("inference_cancelled", state.request_id) from None
        raise
    except YorungeError as error:
        if not state.started or isinstance(error, InferenceFailure):
            raise
        raise InferenceUncertain(state.request_id) from None
    assert result is not None
    return result
