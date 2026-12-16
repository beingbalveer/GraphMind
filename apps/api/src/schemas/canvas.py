from typing import Literal

from pydantic import Field, FiniteFloat, field_validator
from schemas.flashcard import BaseSchema

GraphKind = Literal["conversation", "curriculum"]


class CanvasPoint(BaseSchema):
    x: FiniteFloat
    y: FiniteFloat


class CanvasViewport(CanvasPoint):
    zoom: FiniteFloat = Field(ge=0.05, le=4)


class CanvasLayout(BaseSchema):
    version: str = Field(min_length=1, max_length=32)
    positions: dict[str, CanvasPoint] = Field(max_length=20000)
    viewport: CanvasViewport | None
    topology_key: str = Field(max_length=2000000)
    collapsed_node_ids: list[str] = Field(default_factory=list, max_length=500)
    focus_mode: bool = Field(default=False, strict=True)
    focus_node_id: str | None = Field(default=None, max_length=64)

    @field_validator("collapsed_node_ids")
    @classmethod
    def validate_collapsed_node_ids(cls, value: list[str]) -> list[str]:
        cleaned = list(dict.fromkeys(item.strip() for item in value if item.strip()))
        if any(len(item) > 64 for item in cleaned):
            raise ValueError("Collapsed node IDs must be 64 characters or fewer")
        return cleaned

    @field_validator("focus_node_id")
    @classmethod
    def validate_focus_node_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        return cleaned


class CanvasLayoutWrite(BaseSchema):
    base_revision: int = Field(ge=0)
    layout: CanvasLayout


class CanvasLayoutResponse(BaseSchema):
    layout: CanvasLayout | None
    revision: int
