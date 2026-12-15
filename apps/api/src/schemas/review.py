from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

ReviewRating = Literal["again", "hard", "good", "easy"]


class ReviewBaseSchema(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        from_attributes=True,
    )


class ReviewGradeRequest(ReviewBaseSchema):
    rating: ReviewRating

    @field_validator("rating", mode="before")
    @classmethod
    def normalize_rating(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class FlashcardSchedule(ReviewBaseSchema):
    flashcard_id: str
    difficulty: float
    stability: float
    retrievability: float
    due_at: datetime
    last_review_at: datetime
    reps: int
    lapses: int
    state: str
    elapsed_days: float
    scheduled_days: float


class ReviewQueueCard(ReviewBaseSchema):
    id: str
    workspace_id: str
    source_node_id: str
    chat_id: Optional[str] = None
    source_excerpt: Optional[str] = None
    question: str
    answer: str
    position: int
    created_at: datetime
    updated_at: datetime
    is_new: bool
    is_due: bool
    overdue_days: float = 0.0
    due_at: Optional[datetime] = None
    schedule: Optional[FlashcardSchedule] = None


class ReviewQueueResponse(ReviewBaseSchema):
    workspace_id: str
    items: list[ReviewQueueCard] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
    due_today: int
    overdue: int
    as_of: datetime


class ReviewSummaryResponse(ReviewBaseSchema):
    workspace_id: str
    due_today: int = 0
    overdue: int = 0
    total_cards: int = 0
    reviewed_today: int = 0
    total_reviews: int = 0
    at_risk: int = 0
    next_due_at: Optional[datetime] = None
    as_of: datetime


class ReviewGradeResponse(ReviewBaseSchema):
    workspace_id: str
    flashcard_id: str
    rating: ReviewRating
    reviewed_at: datetime
    next_due_at: datetime
    interval_days: float
    elapsed_days: float
    retrievability_at_review: float
    schedule: FlashcardSchedule


class RatingDistribution(ReviewBaseSchema):
    again: int = 0
    hard: int = 0
    good: int = 0
    easy: int = 0


class UpcomingReviewBucket(ReviewBaseSchema):
    date: str
    count: int = 0


class ReviewStatsResponse(ReviewBaseSchema):
    workspace_id: str
    total_cards: int = 0
    new_cards: int = 0
    reviewed_cards: int = 0
    due_today: int = 0
    overdue: int = 0
    total_reviews: int = 0
    reviews_today: int = 0
    retention_rate: float = 0.0
    rating_distribution: RatingDistribution = Field(default_factory=RatingDistribution)
    average_difficulty: float = 0.0
    average_stability: float = 0.0
    upcoming: list[UpcomingReviewBucket] = Field(default_factory=list)
    as_of: datetime


class DecayAlert(ReviewBaseSchema):
    node_id: str
    chat_id: Optional[str] = None
    excerpt: str
    min_retrievability: float
    days_since_review: float
    due_cards: int
    total_cards: int
    at_risk_cards: int
    topic_ids: list[str] = Field(default_factory=list)
    flashcard_ids: list[str] = Field(default_factory=list)
    is_stale: bool = False
    below_threshold: bool = False
    last_review_at: datetime


class DecayAlertsResponse(ReviewBaseSchema):
    workspace_id: str
    threshold: float
    stale_days: int
    as_of: datetime
    alerts: list[DecayAlert] = Field(default_factory=list)
