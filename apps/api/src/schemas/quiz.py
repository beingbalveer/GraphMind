from datetime import datetime
from typing import List, Literal, Optional, Union

from pydantic import Field, field_validator
from schemas.workspace import BaseSchema

QuizFormat = Literal["multiple_choice", "true_false", "fill_in_blank", "open_ended"]
QuizStatus = Literal["in_progress", "completed"]


class QuizGenerateRequest(BaseSchema):
    node_id: str = Field(min_length=1, max_length=64)
    count: int = Field(default=4, ge=3, le=5)
    formats: Optional[List[QuizFormat]] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    api_key: Optional[str] = Field(default=None, repr=False)
    base_url: Optional[str] = None

    @field_validator("formats")
    @classmethod
    def normalize_formats(
        cls, value: Optional[List[QuizFormat]]
    ) -> Optional[List[QuizFormat]]:
        if value is None:
            return None
        deduped: List[QuizFormat] = []
        for item in value:
            if item not in deduped:
                deduped.append(item)
        if not deduped:
            raise ValueError("formats cannot be empty")
        return deduped


class QuizAnswerInput(BaseSchema):
    question_id: str = Field(min_length=1, max_length=64)
    answer: Union[str, bool] = ""

    @field_validator("answer", mode="before")
    @classmethod
    def stringify_answer(cls, value: object) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        if value is None:
            return ""
        return str(value).strip()


class QuizSubmitRequest(BaseSchema):
    answers: List[QuizAnswerInput] = Field(min_length=1)
    provider: Optional[str] = None
    model: Optional[str] = None
    api_key: Optional[str] = Field(default=None, repr=False)
    base_url: Optional[str] = None


class QuizOptionPublic(BaseSchema):
    id: str
    text: str


class QuizQuestionPublic(BaseSchema):
    id: str
    format: QuizFormat
    question: str
    options: List[QuizOptionPublic] = Field(default_factory=list)
    concept: Optional[str] = None


class QuizResultItem(BaseSchema):
    question_id: str
    question: str
    format: QuizFormat
    concept: Optional[str] = None
    user_answer: str = ""
    is_correct: bool
    correct_answer: str = ""
    explanation: Optional[str] = None
    feedback: Optional[str] = None


class QuizSessionResponse(BaseSchema):
    id: str
    workspace_id: str
    node_id: str
    concept: str
    status: QuizStatus
    total_questions: int
    correct_count: int
    score: float
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None
    questions: List[QuizQuestionPublic] = Field(default_factory=list)
    results: Optional[List[QuizResultItem]] = None
