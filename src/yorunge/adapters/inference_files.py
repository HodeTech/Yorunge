"""Bounded input snapshots and no-clobber result files."""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import TypeVar

from yorunge.adapters.artifact_publisher import ArtifactCodes, ArtifactPublisher, PublicationState
from yorunge.adapters.input_files import (
    anchor_input_root,
    directory_chain,
    owned_descriptor,
    relative_file,
    require_input_files,
    signature,
)
from yorunge.adapters.target_directory import open_target_directory
from yorunge.domain.errors import InferenceFailure, YorungeError
from yorunge.domain.inference import InferenceMetadata
from yorunge.domain.models import Result
from yorunge.domain.wire_limits import JSON_LIMIT

D = TypeVar("D", bound=InferenceMetadata)

_RESULT_CODES = ArtifactCodes(
    failed="inference_output_failed",
    exists="inference_output_exists",
    uncertain="inference_output_uncertain",
    changed="inference_output_failed",
    unreadable="inference_output_failed",
)


def read_file(path: Path, limit: int) -> bytes:
    require_input_files()
    if not isinstance(path, Path):
        raise YorungeError("invalid_request")
    target = anchor_input_root(path)
    try:
        with ExitStack() as resources:
            root, chain = directory_chain(str(target.parent))
            resources.enter_context(owned_descriptor(root))
            file, _ = relative_file(root, target.name)
            resources.enter_context(owned_descriptor(file))
            info = os.fstat(file)
            if not stat.S_ISREG(info.st_mode):
                raise YorungeError("input_invalid")
            if info.st_size > limit:
                raise YorungeError("input_budget_exceeded")
            with os.fdopen(os.dup(file), "rb") as stream:
                content = stream.read(limit + 1)
            if len(content) > limit:
                raise YorungeError("input_budget_exceeded")
            check_root, check_chain = directory_chain(str(target.parent))
            resources.enter_context(owned_descriptor(check_root))
            check_file, _ = relative_file(check_root, target.name)
            resources.enter_context(owned_descriptor(check_file))
            if (
                chain != check_chain
                or len(content) != info.st_size
                or signature(info) != signature(os.fstat(file))
                or signature(info) != signature(os.fstat(check_file))
            ):
                raise YorungeError("input_changed")
            return content
    except (OSError, ValueError):
        raise YorungeError("input_invalid") from None


@contextmanager
def result_writer(target: Path | None) -> Iterator[ArtifactPublisher | None]:
    if target is None:
        yield None
        return
    if not isinstance(target, Path):
        raise YorungeError("invalid_request")
    require_input_files()
    state = PublicationState(_RESULT_CODES)
    directory = open_target_directory(
        anchor_input_root(target),
        invalid="inference_output_failed",
        failed="inference_output_failed",
    )
    writer = ArtifactPublisher(directory, state, prefix=".yorunge-inference-")
    try:
        with owned_descriptor(directory.descriptor, close_code=_RESULT_CODES.failed):
            writer.ensure_absent()
            yield writer
    except BaseException as error:
        state.reraise(error)


def publish_result(
    result_type: type[Result[D]], produce: Callable[[], D], target: Path | None
) -> Result[D]:
    data = None
    try:
        with result_writer(target) as writer:
            data = produce()
            result = result_type(data=data)
            encoded = result.model_dump_json().encode("utf-8") + b"\n"
            if len(encoded) > JSON_LIMIT:
                raise YorungeError("inference_output_failed")
            if writer is not None:
                writer.publish_bytes(encoded)
    except YorungeError as error:
        if data is None:
            raise
        code = (
            "inference_output_conflict" if error.code == "inference_output_exists" else error.code
        )
        raise InferenceFailure(code, data.request_id) from None
    except KeyboardInterrupt:
        if data is None:
            raise
        raise InferenceFailure("inference_cancelled", data.request_id) from None
    return result
