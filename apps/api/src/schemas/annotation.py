from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel
from schemas.workspace import NodeResponse

AnnotationType = Literal["note", "insight", "confusion", "mastery"]
ReexplainAngle = Literal["simpler", "technical", "code_examples", "visual", "tutorial"]

CONTENT_REQUIRED_TYPES = {"note", "insight"}
MAX_ANNOTATION_CHARS = 4000


class BaseSchema(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        from_attributes=True,
    )


class AnnotationCreate(BaseSchema):
    type: AnnotationType
    content: str = Field(default="", max_length=MAX_ANNOTATION_CHARS)

    @model_validator(mode="after")
    def validate_content(self) -> "AnnotationCreate":
        self.content = self.content.strip()
        if self.type in CONTENT_REQUIRED_TYPES and not self.content:
            raise ValueError("Note and insight annotations require non-empty content")
        return self


class AnnotationUpdate(BaseSchema):
    type: Optional[AnnotationType] = None
    content: Optional[str] = Field(default=None, max_length=MAX_ANNOTATION_CHARS)

    @field_validator("content")
    @classmethod
    def strip_optional_content(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return value.strip()

    @model_validator(mode="after")
    def require_change(self) -> "AnnotationUpdate":
        if self.type is None and self.content is None:
            raise ValueError("At least one of type or content must be provided")
        return self


class AnnotationResponse(BaseSchema):
    id: str
    workspace_id: str
    node_id: str
    user_id: str
    type: AnnotationType
    content: str
    created_at: datetime
    updated_at: datetime


class ReexplainRequest(BaseSchema):
    angle: ReexplainAngle
    provider: Optional[str] = None
    model: Optional[str] = None
    api_key: Optional[str] = Field(default=None, repr=False)
    base_url: Optional[str] = None


class ReexplainResponse(BaseSchema):
    node: NodeResponse
    angle: ReexplainAngle
    source_node_id: str
    edge_id: str
