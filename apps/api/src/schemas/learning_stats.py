import datetime as dt
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import Field
from schemas.workspace import BaseSchema

LearningActivityType = Literal["node_explored", "flashcard_reviewed", "quiz_completed"]
FlashcardRating = Literal["got_it", "almost", "review_again"]
StreakState = Literal["active", "at_risk", "frozen", "broken"]


class LearningActivityCreate(BaseSchema):
    event_type: LearningActivityType = Field(description="Meaningful learner action type")
    subject_id: Optional[str] = Field(
        default=None,
        max_length=128,
        description="Node, flashcard, or quiz concept identifier",
    )
    metadata: Dict[str, Any] = Field(default_factory=dict)


class LearningActivityResponse(BaseSchema):
    id: str
    workspace_id: str
    user_id: str
    event_type: str
    subject_id: Optional[str] = None
    activity_date: dt.date
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class FlashcardReviewCreate(BaseSchema):
    rating: FlashcardRating = Field(description="Learner confidence after revealing the answer")


class FlashcardReviewResponse(BaseSchema):
    id: str
    flashcard_id: str
    workspace_id: str
    user_id: str
    due_at: datetime
    interval_days: int
    ease_factor: float
    review_count: int
    last_rating: str
    last_reviewed_at: datetime


class TodaySessionSummary(BaseSchema):
    date: dt.date
    topics_covered: int = 0
    questions_asked: int = 0
    flashcards_reviewed: int = 0
    quizzes_completed: int = 0
    total_actions: int = 0
    is_active: bool = False


class ConsistencyDay(BaseSchema):
    date: dt.date
    count: int = 0
    level: int = 0
    is_today: bool = False
    is_future: bool = False


class ConsistencyWeek(BaseSchema):
    week_start: dt.date
    days: List[ConsistencyDay] = Field(default_factory=list)


class ConsistencyGrid(BaseSchema):
    weeks: List[ConsistencyWeek] = Field(default_factory=list)
    total_active_days: int = 0
    window_start: dt.date
    window_end: dt.date


class MasteryMovementConcept(BaseSchema):
    concept_id: str
    name: str
    mastery_level: str
    confidence_score: float
    last_reviewed_at: datetime


class MasteryMovementSummary(BaseSchema):
    week_start: dt.date
    week_end: dt.date
    quizzed: int = 0
    mastered: int = 0
    concepts: List[MasteryMovementConcept] = Field(default_factory=list)


class DueReviewSummary(BaseSchema):
    due: int = 0
    overdue: int = 0


class StreakStatus(BaseSchema):
    current: int = 0
    longest: int = 0
    state: StreakState = "broken"
    last_qualifying_date: Optional[dt.date] = None
    freeze_used_this_week: bool = False
    can_use_freeze: bool = False
    freeze_target_date: Optional[dt.date] = None
    last_freeze_date: Optional[dt.date] = None


class StreakFreezeCreate(BaseSchema):
    date: Optional[dt.date] = Field(
        default=None,
        description="Missed UTC day to protect; defaults to yesterday",
    )


class LearningStatsDashboard(BaseSchema):
    workspace_id: str
    generated_at: datetime
    today: TodaySessionSummary
    consistency: ConsistencyGrid
    mastery_movement: MasteryMovementSummary
    due_reviews: DueReviewSummary
    streak: StreakStatus
