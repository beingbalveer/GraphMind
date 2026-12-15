"""Contracts for first-run onboarding and curated career path templates."""

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator
from schemas.curriculum import CurriculumSchema
from schemas.roadmap_job import PublicJobSnapshot

OnboardingLevel = Literal["beginner", "intermediate", "advanced"]
MinutesPerDay = Literal[15, 30, 60]
OnboardingStatus = Literal["in_progress", "completed", "skipped"]
OnboardingResponseStatus = Literal["not_started", "in_progress", "completed", "skipped"]


class CareerTemplateTopic(CurriculumSchema):
    id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=180)
    phase_id: str = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=500)
    prerequisites: list[str] = Field(default_factory=list, max_length=100)
    estimated_minutes: int = Field(ge=1, le=20000)


class CareerTemplatePhase(CurriculumSchema):
    id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=180)
    summary: str = Field(min_length=1, max_length=500)
    topic_ids: list[str] = Field(min_length=1, max_length=100)


class CareerTemplate(CurriculumSchema):
    id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=180)
    summary: str = Field(min_length=1, max_length=1000)
    outcome: str = Field(min_length=1, max_length=2000)
    category: str = Field(min_length=1, max_length=64)
    phases: list[CareerTemplatePhase] = Field(min_length=1, max_length=20)
    topics: list[CareerTemplateTopic] = Field(min_length=1, max_length=500)


class CareerTemplateRoadmapRequest(CurriculumSchema):
    level: OnboardingLevel = "beginner"
    minutes_per_day: MinutesPerDay = 30
    goal: str | None = Field(default=None, max_length=8000)

    @field_validator("goal", mode="before")
    @classmethod
    def optional_goal(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) < 10:
            raise ValueError("Describe your learning goal in at least ten characters")
        return cleaned


class OnboardingSubmitRequest(CurriculumSchema):
    goal: str = Field(default="", max_length=8000)
    level: OnboardingLevel
    minutes_per_day: MinutesPerDay
    career_template_id: str | None = Field(default=None, max_length=64)

    @field_validator("goal", mode="before")
    @classmethod
    def normalize_goal(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("career_template_id", mode="before")
    @classmethod
    def normalize_template_id(cls, value: object) -> object:
        if value is None or not isinstance(value, str):
            return value
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def require_goal_or_template(self) -> "OnboardingSubmitRequest":
        if self.goal and len(self.goal) < 10:
            raise ValueError("Describe your learning goal in at least ten characters")
        if not self.goal and not self.career_template_id:
            raise ValueError("Describe your learning goal in at least ten characters")
        return self


class OnboardingState(CurriculumSchema):
    needs_onboarding: bool
    status: OnboardingResponseStatus
    goal: str | None = None
    level: OnboardingLevel | None = None
    minutes_per_day: MinutesPerDay | None = None
    career_template_id: str | None = None
    roadmap_job_id: str | None = None
    workspace_id: str | None = None
    job: PublicJobSnapshot | None = None


class OnboardingSkipResponse(CurriculumSchema):
    status: OnboardingStatus
    updated_at: datetime
