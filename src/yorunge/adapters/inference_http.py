"""One owned native inference exchange, including model discovery."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Sequence
from typing import TypeVar

from pydantic import TypeAdapter, ValidationError

from yorunge.adapters.catalog_http import LLM, ContextLoader, read_llm_model, service_credential
from yorunge.adapters.http_session import HttpSession
from yorunge.adapters.secrets import EnvSecretReader
from yorunge.application.credentials import resolve_credential
from yorunge.application.http_transport import HttpRequest, HttpStatusFailure, HttpTransport
from yorunge.application.inference import field_header
from yorunge.application.response_json import JSON_LIMIT, parse_json, scan_for_secret
from yorunge.domain.credentials import SecretValue
from yorunge.domain.errors import InferenceUncertain, YorungeError
from yorunge.domain.inference import SECONDS, LlmTask, ResponseId
from yorunge.domain.models import Model

T = TypeVar("T", bound=Model)
_ENDPOINTS: dict[LlmTask, str] = {
    "chat": "chat/completions",
    "embedding": "embeddings",
    "rerank": "rerank",
}


def request_id(headers: Sequence[tuple[str, str]], secret: SecretValue) -> str | None:
    try:
        value = field_header(headers, "x-request-id", secret)
        return TypeAdapter(ResponseId).validate_python(value, strict=True) if value else None
    except (YorungeError, ValidationError):
        return None


def validate_request_body(body: bytes, secret: SecretValue) -> None:
    try:
        scan_for_secret(parse_json(body), secret)
    except YorungeError:
        raise YorungeError("invalid_request") from None


async def read_json(
    transport: HttpTransport,
    request: HttpRequest,
    deadline: float,
    secret: SecretValue,
    decode: Callable[[bytes, Sequence[tuple[str, str]]], T],
) -> T:
    identifier = None
    try:
        async with transport.open(request, deadline=deadline) as response:
            headers = response.headers
            identifier = request_id(headers, secret)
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
        if error.status_code == 402:
            raise YorungeError("inference_payment_required") from None
        if error.status_code == 422:
            raise YorungeError("invalid_request") from None
        if error.status_code in (400, 401, 403, 404, 429):
            raise
    except asyncio.CancelledError:
        raise
    except YorungeError:
        pass
    raise InferenceUncertain(identifier) from None


def run_llm(
    loader: ContextLoader,
    task: LlmTask,
    model_id: str,
    body: bytes,
    decode: Callable[[bytes, Sequence[tuple[str, str]], SecretValue, str, str], T],
) -> T:
    with HttpSession() as session:
        context, profile = loader()
        resolved = resolve_credential(profile, LLM, EnvSecretReader())
        validate_request_body(body, resolved.secret)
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
            )

        return session.call(exchange)
