"""Weekly learning challenge DTOs (§8.3)."""

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator
from schemas.curriculum import CurriculumSchema
from schemas.public import SNAPSHOT_VERSION_PATTERN, TEMPLATE_ID_PATTERN

ChallengeWindowStatus = Literal["upcoming", "active", "ended"]


class WeeklyChallengeSeed(CurriculumSchema):
    week_key: str = Field(min_length=1, max_length=32)
    title: str = Field(min_length=1, max_length=180)
    summary: str = Field(default="", max_length=2000)
    starter_template_id: str = Field(min_length=1, max_length=64, pattern=TEMPLATE_ID_PATTERN)
    starter_snapshot_version: str = Field(
        min_length=1, max_length=32, pattern=SNAPSHOT_VERSION_PATTERN
    )
    target_completions: int = Field(default=3, ge=1, le=1000)
    starts_at: datetime
    ends_at: datetime

    @field_validator("week_key", "title")
    @classmethod
    def strip_label(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("This field cannot be blank")
        return cleaned

    @model_validator(mode="after")
    def valid_window(self) -> "WeeklyChallengeSeed":
        if self.ends_at <= self.starts_at:
            raise ValueError("The challenge end must be after its start")
        return self


class WeeklyChallengeBadge(CurriculumSchema):
    key: str = Field(min_length=1, max_length=96)
    label: str = Field(min_length=1, max_length=180)
    earned_at: datetime


class WeeklyChallengeView(CurriculumSchema):
    id: str = Field(min_length=1, max_length=64)
    week_key: str = Field(min_length=1, max_length=32)
    title: str = Field(min_length=1, max_length=180)
    summary: str = Field(default="", max_length=2000)
    starter_template_id: str = Field(min_length=1, max_length=64)
    starter_snapshot_version: str = Field(min_length=1, max_length=32)
    target_completions: int = Field(ge=1, le=1000)
    starts_at: datetime
    ends_at: datetime
    window_status: ChallengeWindowStatus
    joined: bool = False
    completed_count: int = Field(default=0, ge=0)
    completed_at: datetime | None = None
    workspace_id: str | None = None
    badge: WeeklyChallengeBadge | None = None


class WeeklyChallengeList(CurriculumSchema):
    items: list[WeeklyChallengeView] = Field(default_factory=list, max_length=200)


class WeeklyChallengeJoinRequest(CurriculumSchema):
    workspace_id: str | None = Field(default=None, min_length=1, max_length=64)
