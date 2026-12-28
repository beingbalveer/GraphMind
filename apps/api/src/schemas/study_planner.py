"""Contracts for the study session planner and daily revision digest."""

from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

StudyPlanItemKind = Literal["review", "lesson", "quiz", "concept"]
StudyPlanTargetKind = Literal["flashcard", "concept", "node", "topic"]
DigestQuizMode = Literal["choices", "reveal"]


class BasePlannerSchema(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        from_attributes=True,
    )


class StudyPlanCreateRequest(BasePlannerSchema):
    """Generate a plan for the supplied budget, or the preference-derived default."""

    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        extra="forbid",
    )

    available_minutes: Optional[int] = Field(default=None, ge=5, le=240)


class StudyPlanUpdateRequest(BasePlannerSchema):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        extra="forbid",
    )

    completed: bool


class StudyPlanItemUpdateRequest(BasePlannerSchema):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        extra="forbid",
    )

    completed: bool


class StudyPlanItemResponse(BasePlannerSchema):
    id: str
    plan_id: str
    position: int
    kind: StudyPlanItemKind
    title: str
    reason: str
    minutes: int
    target_kind: StudyPlanTargetKind
    target_ref: dict[str, Any]
    completed: bool
    completed_at: Optional[datetime] = None


class StudyPlanResponse(BasePlannerSchema):
    id: str
    workspace_id: str
    available_minutes: int
    total_minutes: int
    completed: bool
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    items: list[StudyPlanItemResponse] = Field(default_factory=list)


class DigestConceptReview(BasePlannerSchema):
    concept_id: str
    name: str
    description: Optional[str] = None
    mastery_level: str
    reason: str
    target_ref: dict[str, Any]


class DigestQuizOption(BasePlannerSchema):
    id: str
    text: str
    is_correct: bool


class DigestQuiz(BasePlannerSchema):
    source_kind: Literal["flashcard", "concept"]
    question: str
    answer: str
    mode: DigestQuizMode
    options: list[DigestQuizOption] = Field(default_factory=list)
    target_ref: dict[str, Any]


class DigestInsight(BasePlannerSchema):
    title: str
    body: str
    concept_ids: list[str] = Field(default_factory=list)
    target_ref: dict[str, Any] = Field(default_factory=dict)


class DigestPayload(BasePlannerSchema):
    concepts: list[DigestConceptReview] = Field(default_factory=list)
    quiz: Optional[DigestQuiz] = None
    insight: Optional[DigestInsight] = None


class DailyDigestResponse(BasePlannerSchema):
    id: str
    workspace_id: str
    digest_date: date
    payload: DigestPayload
    daily_minutes: int
    dismissed: bool = False
    dismissed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
