"""Study buddy DTOs (§8.2): anonymized signals and revocable notes, never content."""

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator
from schemas.curriculum import CurriculumSchema

BuddyPairStatus = Literal["pending", "active", "revoked"]
BuddyRole = Literal["requester", "partner"]
BuddySignalStatus = Literal["not_started", "in_progress", "completed"]


class BuddyInviteResponse(CurriculumSchema):
    pair_id: str = Field(min_length=1, max_length=64)
    invite_code: str = Field(min_length=4, max_length=64)
    status: BuddyPairStatus = "pending"
    expires_at: datetime
    created_at: datetime


class BuddyAcceptRequest(CurriculumSchema):
    invite_code: str = Field(min_length=4, max_length=64)
    workspace_id: str = Field(min_length=1, max_length=64)

    @field_validator("invite_code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if len(cleaned) < 4:
            raise ValueError("Enter a valid invite code")
        return cleaned


class BuddyPairView(CurriculumSchema):
    id: str = Field(min_length=1, max_length=64)
    status: BuddyPairStatus
    role: BuddyRole
    created_at: datetime
    accepted_at: datetime | None = None


class BuddySignal(CurriculumSchema):
    """Only a topic title plus an exploration pattern; no content or private IDs."""

    title: str = Field(min_length=1, max_length=180)
    status: BuddySignalStatus
    session_count: int = Field(ge=0, le=100000)
    last_explored_at: datetime | None = None
    also_in_your_roadmap: bool = False


class BuddyNoteCreate(CurriculumSchema):
    body: str = Field(min_length=1, max_length=1000)

    @field_validator("body")
    @classmethod
    def strip_note(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Write a note before sending")
        return cleaned


class BuddyNoteView(CurriculumSchema):
    id: str = Field(min_length=1, max_length=64)
    body: str = Field(min_length=1, max_length=1000)
    mine: bool
    created_at: datetime


class StudyBuddyState(CurriculumSchema):
    pair: BuddyPairView | None = None
    signals: list[BuddySignal] = Field(default_factory=list, max_length=100)
    notes: list[BuddyNoteView] = Field(default_factory=list, max_length=500)
