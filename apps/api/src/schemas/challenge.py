from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel


class BaseSchema(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        from_attributes=True,
    )


class ChallengeDraft(BaseSchema):
    problem_statement: str = Field(min_length=1, max_length=6000)
    starter_code: str = Field(default="", max_length=12000)
    language: Optional[str] = Field(default=None, max_length=32)

    @field_validator("problem_statement")
    @classmethod
    def require_statement(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Problem statement cannot be blank")
        return cleaned

    @field_validator("starter_code")
    @classmethod
    def require_starter_code(cls, value: str) -> str:
        return value.rstrip()


class ChallengeReview(BaseSchema):
    summary: str = Field(min_length=1, max_length=4000)
    what_is_right: list[str] = Field(default_factory=list)
    what_is_wrong: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)

    @field_validator("summary")
    @classmethod
    def require_summary(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Review summary cannot be blank")
        return cleaned

    @field_validator("what_is_right", "what_is_wrong", "next_steps", mode="before")
    @classmethod
    def normalize_items(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            cleaned = value.strip()
            return [cleaned] if cleaned else []
        if isinstance(value, list):
            items: list[str] = []
            for item in value:
                if not isinstance(item, str):
                    raise ValueError("Review items must be strings")
                cleaned = item.strip()
                if cleaned:
                    items.append(cleaned)
            return items
        raise ValueError("Review items must be a list of strings")


class ChallengeGenerateRequest(BaseSchema):
    language: Optional[str] = Field(default=None, max_length=32, pattern=r"^[A-Za-z0-9+#._-]+$")
    provider: Optional[str] = None
    model: Optional[str] = None
    api_key: Optional[str] = Field(default=None, repr=False)
    base_url: Optional[str] = None

    @field_validator("language")
    @classmethod
    def normalize_language(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("Language cannot be blank")
        return cleaned


class ChallengeSubmissionRequest(BaseSchema):
    code: str = Field(min_length=1, max_length=20000)
    provider: Optional[str] = None
    model: Optional[str] = None
    api_key: Optional[str] = Field(default=None, repr=False)
    base_url: Optional[str] = None

    @field_validator("code")
    @classmethod
    def require_code(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Code cannot be blank")
        return value


class ChallengeSubmissionResponse(BaseSchema):
    id: str
    challenge_id: str
    code: str
    review_status: str
    review: Optional[ChallengeReview] = None
    review_error: Optional[str] = None
    created_at: datetime


class CodeChallengeResponse(BaseSchema):
    id: str
    workspace_id: str
    node_id: str
    source_node_id: str
    problem_statement: str
    starter_code: str
    language: str
    created_at: datetime
    updated_at: datetime
    latest_submission: Optional[ChallengeSubmissionResponse] = None
