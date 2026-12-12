"""Native Platform vision limits and typed detections."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from yorunge.domain.inference import InferenceMetadata, ResponseId
from yorunge.domain.models import Model

IMAGE_BYTES = 896 * 1024
IMAGE_EDGE = 4096
DETECTIONS_LIMIT = 1000
Dimension = Annotated[int, Field(ge=1, le=IMAGE_EDGE)]
Probability = Annotated[float, Field(ge=0, le=1)]
Coordinate = Annotated[float, Field(ge=0)]


class Detection(Model):
    class_name: ResponseId
    confidence: Probability
    bbox: tuple[Coordinate, Coordinate, Coordinate, Coordinate]


class VisionResult(InferenceMetadata):
    version_id: ResponseId
    version_tag: ResponseId
    image_width: Dimension
    image_height: Dimension
    reported_width: Dimension | None
    reported_height: Dimension | None
    inference_ms: Annotated[float, Field(ge=0)] | None
    task: Literal["detect"] = "detect"
    bbox_format: Literal["xyxy"] = "xyxy"
    coordinate_unit: None = None
    detections: tuple[Detection, ...] = Field(max_length=DETECTIONS_LIMIT)
