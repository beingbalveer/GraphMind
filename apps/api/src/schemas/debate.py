from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel

DebateSide = Literal["a", "b"]
DebateSessionStatus = Literal["active", "summarized", "exited"]
DebateSpeaker = Literal["learner", "opponent", "moderator"]


class BaseSchema(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        from_attributes=True,
    )


class StrictSchema(BaseSchema):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        from_attributes=True,
        extra="forbid",
    )


def _clean_list(values: list[str]) -> list[str]:
    cleaned: list[str] = []
    for value in values:
        text = value.strip()
        if not text:
            raise ValueError("List items cannot be blank")
        cleaned.append(text)
    return cleaned


class DebateViewpoint(BaseSchema):
    side: DebateSide
    title: str = Field(min_length=1, max_length=200)
    thesis: str = Field(min_length=1, max_length=1000)
    key_arguments: List[str] = Field(min_length=1, max_length=5)

    @field_validator("title", "thesis")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Text cannot be blank")
        return cleaned

    @field_validator("key_arguments")
    @classmethod
    def clean_arguments(cls, value: list[str]) -> list[str]:
        return _clean_list(value)


class DebateOpeningPayload(BaseSchema):
    viewpoints: List[DebateViewpoint] = Field(min_length=2, max_length=2)
    opening_prompt: str = Field(min_length=1, max_length=1000)

    @field_validator("opening_prompt")
    @classmethod
    def strip_opening_prompt(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Opening prompt cannot be blank")
        return cleaned

    @model_validator(mode="after")
    def validate_two_opposing_sides(self) -> "DebateOpeningPayload":
        sides = [viewpoint.side for viewpoint in self.viewpoints]
        if set(sides) != {"a", "b"} or len(sides) != 2:
            raise ValueError("Opening viewpoints must contain one side 'a' and one side 'b'")
        return self


class DebateSessionCreate(StrictSchema):
    node_id: Optional[str] = Field(default=None, max_length=64)
    topic: Optional[str] = Field(default=None, max_length=4000)

    @field_validator("node_id")
    @classmethod
    def clean_node_id(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("topic")
    @classmethod
    def clean_topic(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Topic cannot be blank")
        return cleaned

    @model_validator(mode="after")
    def validate_source(self) -> "DebateSessionCreate":
        if bool(self.node_id) == bool(self.topic):
            raise ValueError("Provide exactly one of nodeId or topic")
        return self


class DebateTurnRequest(StrictSchema):
    content: str = Field(min_length=1, max_length=8000)
    side: Optional[DebateSide] = None

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Argument cannot be blank")
        return cleaned


class DebateTurnResponse(BaseSchema):
    id: str
    session_id: str
    turn_index: int
    speaker: DebateSpeaker
    content: str
    created_at: datetime


class DebateSessionResponse(BaseSchema):
    id: str
    workspace_id: str
    node_id: Optional[str] = None
    topic: str
    status: DebateSessionStatus
    learner_side: Optional[DebateSide] = None
    viewpoints: List[DebateViewpoint]
    opening_prompt: str
    summary: Optional[str] = None
    turns: List[DebateTurnResponse]
    created_at: datetime
    updated_at: datetime
    closed_at: Optional[datetime] = None
