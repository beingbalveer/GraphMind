from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel

VoteValue = Literal["resonated", "not_resonated"]


class BaseSchema(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        from_attributes=True,
    )


class GenerationConfig(BaseSchema):
    provider: Optional[str] = None
    model: Optional[str] = None
    api_key: Optional[str] = Field(default=None, repr=False)
    base_url: Optional[str] = None


class AnalogyGenerateRequest(GenerationConfig):
    pass


class AnalogyDraft(BaseSchema):
    background: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=140)
    text: str = Field(min_length=1, max_length=1600)
    explanation: Optional[str] = Field(default=None, max_length=1200)

    @field_validator("background", "title", "text")
    @classmethod
    def strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Analogy text cannot be blank")
        return cleaned

    @field_validator("explanation")
    @classmethod
    def strip_optional(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class AnalogyDraftBatch(BaseSchema):
    analogies: List[AnalogyDraft] = Field(min_length=2, max_length=3)


class AnalogyItemResponse(BaseSchema):
    id: str
    background: str
    title: str
    text: str
    explanation: Optional[str] = None
    vote: Optional[VoteValue] = None


class AnalogySetResponse(BaseSchema):
    node_id: str
    generation_id: Optional[str] = None
    analogies: List[AnalogyItemResponse] = Field(default_factory=list)
    created_at: Optional[datetime] = None


class AnalogyVoteRequest(BaseSchema):
    vote: VoteValue


class ComparisonGenerateRequest(GenerationConfig):
    node_a_id: str = Field(min_length=1, max_length=64)
    node_b_id: str = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def distinct_nodes(self) -> "ComparisonGenerateRequest":
        if self.node_a_id == self.node_b_id:
            raise ValueError("Choose two distinct concepts to compare")
        return self


class ComparisonDimension(BaseSchema):
    label: str = Field(min_length=1, max_length=120)
    concept_a: str = Field(min_length=1, max_length=1200)
    concept_b: str = Field(min_length=1, max_length=1200)


class ComparisonExerciseDraft(BaseSchema):
    prompt: str = Field(min_length=1, max_length=1200)
    accepted_answers: List[str] = Field(min_length=1, max_length=6)
    explanation: str = Field(min_length=1, max_length=1200)
    hint: Optional[str] = Field(default=None, max_length=400)

    @field_validator("accepted_answers")
    @classmethod
    def clean_answers(cls, answers: List[str]) -> List[str]:
        cleaned: List[str] = []
        for answer in answers:
            normalized = answer.strip()
            if normalized and normalized not in cleaned:
                cleaned.append(normalized[:160])
        if not cleaned:
            raise ValueError("At least one accepted answer is required")
        return cleaned[:6]

    @field_validator("prompt", "explanation")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Exercise text cannot be blank")
        return cleaned


class ComparisonDraft(BaseSchema):
    concept_a: str = Field(min_length=1, max_length=200)
    concept_b: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=1600)
    dimensions: List[ComparisonDimension] = Field(min_length=2, max_length=8)
    exercises: List[ComparisonExerciseDraft] = Field(min_length=1, max_length=8)


class ComparisonExercisePublic(BaseSchema):
    id: str
    prompt: str
    hint: Optional[str] = None


class ComparisonAttemptResultItem(BaseSchema):
    exercise_id: str
    submitted: str
    correct: bool
    correct_answers: List[str]
    explanation: str


class ComparisonAttemptResponse(BaseSchema):
    id: str
    comparison_id: str
    client_attempt_id: str
    attempt_number: int
    answers: Dict[str, str] = Field(default_factory=dict)
    results: List[ComparisonAttemptResultItem] = Field(default_factory=list)
    correct_count: int
    total_count: int
    created_at: datetime


class ComparisonAttemptCreate(BaseSchema):
    attempt_id: str = Field(min_length=8, max_length=64)
    answers: Dict[str, str] = Field(default_factory=dict)

    @field_validator("attempt_id")
    @classmethod
    def strip_attempt_id(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 8:
            raise ValueError("attemptId must be at least 8 characters")
        return cleaned

    @field_validator("answers")
    @classmethod
    def cap_answers(cls, answers: Dict[str, str]) -> Dict[str, str]:
        cleaned: Dict[str, str] = {}
        for key, value in list(answers.items())[:20]:
            if isinstance(key, str) and isinstance(value, str):
                cleaned[key[:64]] = value[:400]
        return cleaned


class ComparisonResponse(BaseSchema):
    id: str
    workspace_id: str
    node_a_id: str
    node_b_id: str
    concept_a: str
    concept_b: str
    summary: str
    dimensions: List[ComparisonDimension]
    exercises: List[ComparisonExercisePublic]
    created_at: datetime
    latest_attempt: Optional[ComparisonAttemptResponse] = None
