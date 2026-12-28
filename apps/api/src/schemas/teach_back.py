from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

TeachBackVerdict = Literal["adequate", "needs_revision"]
TeachBackSessionStatus = Literal["active", "completed"]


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


def _clean_text_list(values: list[str]) -> list[str]:
    cleaned: list[str] = []
    for value in values:
        text = value.strip()
        if not text:
            raise ValueError("List items cannot be blank")
        cleaned.append(text)
    return cleaned


class TeachBackJargonTerm(BaseSchema):
    term: str = Field(min_length=1, max_length=200)
    explanation: str = Field(min_length=1, max_length=1000)

    @field_validator("term", "explanation")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Jargon details cannot be blank")
        return cleaned


class TeachBackEvaluationPayload(BaseSchema):
    verdict: TeachBackVerdict
    strengths: list[str] = Field(min_length=1, max_length=5)
    jargon_terms: list[TeachBackJargonTerm] = Field(default_factory=list, max_length=5)
    gaps: list[str] = Field(default_factory=list, max_length=5)
    probing_questions: list[str] = Field(min_length=1, max_length=3)
    summary: str = Field(min_length=1, max_length=2000)

    @field_validator("strengths", "gaps", "probing_questions")
    @classmethod
    def clean_list(cls, value: list[str]) -> list[str]:
        return _clean_text_list(value)

    @field_validator("summary")
    @classmethod
    def strip_summary(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Summary cannot be blank")
        return cleaned


class TeachBackSessionCreate(StrictSchema):
    pass


class TeachBackEvaluationRequest(StrictSchema):
    explanation: str = Field(min_length=1, max_length=8000)
    provider: Optional[str] = None
    model: Optional[str] = None
    api_key: Optional[str] = Field(default=None, repr=False)
    base_url: Optional[str] = None

    @field_validator("explanation")
    @classmethod
    def strip_explanation(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Explanation cannot be blank")
        return cleaned


class TeachBackEvaluationResponse(BaseSchema):
    id: str
    session_id: str
    revision: int
    explanation: str
    evaluation: TeachBackEvaluationPayload
    adequate: bool
    provider: Optional[str] = None
    model: Optional[str] = None
    created_at: datetime


class TeachBackSessionResponse(BaseSchema):
    id: str
    workspace_id: str
    node_id: str
    status: TeachBackSessionStatus
    completed_at: Optional[datetime] = None
    completed_by_evaluation_id: Optional[str] = None
    evaluations: list[TeachBackEvaluationResponse]
    latest_evaluation: Optional[TeachBackEvaluationResponse] = None
    can_complete: bool
    created_at: datetime
    updated_at: datetime
