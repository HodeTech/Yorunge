"""Bind one Platform predict POST to independent catalog and inference credentials."""

from __future__ import annotations

import time
from functools import partial
from pathlib import Path

from yorunge.adapters.catalog_http import (
    PLATFORM,
    ContextLoader,
    read_platform_detection,
    service_credential,
)
from yorunge.adapters.http_session import HttpSession
from yorunge.adapters.inference_http import Dispatch, read_json, validate_request_values
from yorunge.adapters.secrets import EnvSecretReader
from yorunge.application.credentials import resolve_credential
from yorunge.application.http_transport import HttpRequest, HttpTransport
from yorunge.application.vision import Image, multipart, vision_result
from yorunge.domain.credentials import EnvReference, ResolvedCredential, SecretValue
from yorunge.domain.errors import InferenceFailure, InferenceUncertain, YorungeError
from yorunge.domain.inference import SECONDS
from yorunge.domain.vision import VisionResult


def _reject_secret_image(image: Image, secret: SecretValue) -> None:
    value = secret.reveal().encode("utf-8")
    if value == image.content or (len(value) >= 8 and value in image.content):
        raise YorungeError("invalid_request")


def run_predict(
    loader: ContextLoader,
    owner: str,
    slug: str,
    version_tag: str,
    image: Image,
    result_out: Path | None,
) -> VisionResult:
    state = Dispatch()
    result: VisionResult | None = None
    try:
        with HttpSession() as session:
            context, profile = loader()
            name = profile.model_inference_key_env
            if name is None:
                raise YorungeError("credential_unavailable")
            if name in (profile.platform_key_env, profile.llm_key_env):
                raise YorungeError("invalid_credential")
            reader = EnvSecretReader()
            catalog_credential = resolve_credential(profile, PLATFORM, reader)
            ref = EnvReference(service_id=PLATFORM, name=name)
            secret = reader.read(ref)
            if secret.reveal() == catalog_credential.secret.reveal():
                raise YorungeError("invalid_credential")
            credential = ResolvedCredential(ref, catalog_credential.target, secret)
            headers_credential = service_credential(credential, PLATFORM)
            selected = (
                context.profile,
                f"{owner}/{slug}",
                owner,
                slug,
                version_tag,
                str(result_out) if result_out else None,
            )
            for item in (catalog_credential.secret, secret):
                validate_request_values(selected, item)
                _reject_secret_image(image, item)
            deadline = time.monotonic() + SECONDS

            async def exchange(transport: HttpTransport) -> VisionResult:
                model, version, detected = await read_platform_detection(
                    transport, catalog_credential, secret, deadline, owner, slug, version_tag
                )
                validate_request_values((model.model_id, version.version_id), secret)
                body, content_type = multipart(image, version.version_id)
                request = HttpRequest(
                    credential.target,
                    "POST",
                    "inference/predict",
                    headers=(("Content-Type", content_type), ("Accept", "application/json")),
                    content=body,
                    credential=headers_credential,
                    service_id=PLATFORM,
                )
                decode = partial(
                    vision_result,
                    secret=secret,
                    catalog_secret=catalog_credential.secret,
                    profile=context.profile,
                    model_id=model.model_id,
                    version_id=version.version_id,
                    version_tag=version.version_tag,
                    source=image,
                    detected_task=detected,
                )
                return await read_json(
                    transport,
                    request,
                    deadline,
                    secret,
                    decode,
                    state,
                    extra_secret=catalog_credential.secret,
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
