from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import ConfigDict, Field, JsonValue, field_validator, model_validator
from schemas.flashcard import BaseSchema


class CurriculumSchema(BaseSchema):
    model_config = ConfigDict(extra="forbid")


class Duration(CurriculumSchema):
    value: Decimal = Field(gt=0)
    unit: Literal["weeks", "months"]

    @model_validator(mode="after")
    def whole_study_weeks(self) -> "Duration":
        weeks = self.value * (4 if self.unit == "months" else 1)
        if weeks != weeks.to_integral_value() or not 1 <= weeks <= 104:
            raise ValueError(
                "Choose a duration equal to 1–104 whole study weeks (one month = four weeks)"
            )
        return self


class RoadmapRequest(CurriculumSchema):
    title: str | None = Field(default=None, max_length=180)
    prompt: str = Field(min_length=10, max_length=8000)
    level: Literal["beginner", "intermediate", "advanced"] = "beginner"
    background: str | None = Field(default=None, max_length=4000)
    duration: Duration | None = None
    hours_per_week: Decimal | None = Field(default=None, ge=Decimal("0.5"), le=80)
    # Optional Learning Studio generator extensions (LSI-020). Additive and
    # backward compatible: absent fields keep their previous behavior, while
    # unknown fields are still rejected by ``extra="forbid"`` rather than dropped.
    outcome: str | None = Field(default=None, max_length=2000)
    known_skills: list[str] = Field(default_factory=list, max_length=50)
    reference_url: str | None = Field(default=None, max_length=2048)
    sample_template_ref: str | None = Field(default=None, max_length=100)
    # Optional deadline profile (auto-curriculum): a target calendar date paired
    # with a daily study budget. Semantic pairing and range rules live in
    # ``services.roadmap.generator_request``; existing requests keep both unset.
    target_date: date | None = None
    daily_minutes: int | None = None
    career_template_id: str | None = Field(default=None, max_length=64)

    @field_validator(
        "title",
        "background",
        "outcome",
        "reference_url",
        "sample_template_ref",
        "career_template_id",
        mode="before",
    )
    @classmethod
    def optional_text(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator("known_skills")
    @classmethod
    def known_skill_labels(cls, value: list[str]) -> list[str]:
        labels = []
        for skill in value:
            label = skill.strip()
            if not label or len(label) > 120:
                raise ValueError("Keep each known skill within 120 characters")
            labels.append(label)
        return labels

    @field_validator("prompt")
    @classmethod
    def useful_prompt(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 10:
            raise ValueError("Describe your learning goal in at least ten characters")
        return value

    @field_validator("hours_per_week")
    @classmethod
    def half_hour_steps(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and value % Decimal("0.5"):
            raise ValueError("Use half-hour increments for hours per week")
        return value


class LearningProfile(RoadmapRequest):
    study_weeks: int | None = Field(default=None, ge=1, le=104)
    weekly_minutes: int | None = Field(default=None, ge=30, le=4800)
    # Server UTC date captured when a deadline request is normalized. Additive
    # and null for non-deadline roadmaps.
    start_date: date | None = None
    outcome: str = Field(min_length=1, max_length=2000)
    assumptions: list[str] = Field(default_factory=list, max_length=30)
    known_skills: list[str] = Field(default_factory=list, max_length=100)
    # Provenance of a copy saved from a published public snapshot (LSI-028):
    # ``template_id:snapshot_version``. Optional and additive so generated
    # roadmaps keep their previous (unset) behavior.
    source_snapshot_ref: str | None = Field(default=None, max_length=100)


class CurriculumItemData(CurriculumSchema):
    id: str = Field(min_length=1, max_length=64)
    kind: Literal["root", "phase", "group", "choice", "topic"]
    title: str = Field(min_length=1, max_length=180)
    brief: str = Field(default="", max_length=4000)
    objectives: list[str] = Field(default_factory=list, max_length=12)
    exercise: str | None = Field(default=None, max_length=4000)
    format: Literal["concepts", "practice", "project"] | None = None
    order: int = Field(ge=0)
    path: Literal["core", "further"] = "core"
    estimate_minutes: int | None = Field(default=None, ge=1, le=100000)
    participation: Literal["active", "archived"] = "active"
    content_markdown: str | None = Field(default=None, max_length=65536)

    @field_validator("objectives")
    @classmethod
    def objective_lengths(cls, value: list[str]) -> list[str]:
        if any(len(objective) > 500 for objective in value):
            raise ValueError("Keep each objective within 500 characters")
        return value


class CurriculumRelationData(CurriculumSchema):
    source_id: str
    target_id: str
    kind: Literal["contains", "prerequisite", "recommended_next", "alternative"]


class ChoiceData(CurriculumSchema):
    choice_id: str
    selected_id: str
    rationale: str = Field(min_length=1, max_length=2000)


class WeeklySession(CurriculumSchema):
    week: int = Field(ge=1)
    topic_id: str
    sequence: int = Field(ge=0)
    minutes: int = Field(ge=1, le=4800)


class SourceData(CurriculumSchema):
    id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=1000)
    url: str | None = Field(default=None, max_length=2048)
    reference_id: str | None = None
    locator: str | None = Field(default=None, max_length=1000)
    verified_at: datetime
    status: Literal["inspected", "grounded", "unavailable"]
    access: Literal["free", "paid", "unknown"]
    kind: str = Field(min_length=1, max_length=100)
    evidence: str = Field(max_length=32768)
    provenance: dict[str, JsonValue] = Field(default_factory=dict)


class ResourceData(CurriculumSchema):
    topic_id: str
    source_id: str
    order: int = Field(ge=0)
    rationale: str = Field(max_length=2000)
    evidence_excerpt: str | None = Field(default=None, min_length=80, max_length=500)
    objective_index: int | None = Field(default=None, ge=0, le=11)


class CurriculumCandidate(CurriculumSchema):
    title: str = Field(min_length=1, max_length=180)
    outcome: str = Field(min_length=1, max_length=2000)
    assumptions: list[str] = Field(default_factory=list, max_length=30)
    items: list[CurriculumItemData] = Field(min_length=1, max_length=1200)
    relations: list[CurriculumRelationData] = Field(default_factory=list, max_length=5000)
    choices: list[ChoiceData] = Field(default_factory=list, max_length=200)
    sessions: list[WeeklySession] = Field(default_factory=list, max_length=10000)
    # Active recommendations remain limited to three per topic by validation.
    # Retained archived lessons also keep their references within the 1200-item bound.
    resources: list[ResourceData] = Field(default_factory=list, max_length=3600)


class ValidationIssue(CurriculumSchema):
    code: str
    item_id: str | None = None
    message: str
    severity: Literal["error", "warning"] = "error"


class ValidationReport(CurriculumSchema):
    valid: bool
    issues: list[ValidationIssue]
    core_minutes: int
    capacity_minutes: int | None


class TopicProgressData(CurriculumSchema):
    topic_id: str
    status: Literal["not_started", "in_progress", "completed"] = "not_started"
    completed_at: datetime | None = None


class PrerequisiteRef(CurriculumSchema):
    topic_id: str
    title: str


class TopicGateState(CurriculumSchema):
    topic_id: str
    locked: bool = False
    prerequisites: list[PrerequisiteRef] = Field(default_factory=list)
    missing_prerequisites: list[PrerequisiteRef] = Field(default_factory=list)


class SelfAssessmentRequest(CurriculumSchema):
    status: Literal["ready", "needs_practice"]


class TopicSelfAssessmentData(CurriculumSchema):
    topic_id: str
    status: Literal["ready", "needs_practice"]
    updated_at: datetime


class PrerequisiteValidationRequest(CurriculumSchema):
    topic_id: str | None = Field(default=None, max_length=64)
    topic_ids: list[str] = Field(default_factory=list, max_length=10)
    prompt: str | None = Field(default=None, max_length=4000)

    @field_validator("prompt", mode="before")
    @classmethod
    def optional_prompt(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("prompt must be a string")
        return value.strip() or None


class PrerequisiteValidationResult(CurriculumSchema):
    needs_attention: bool = False
    message: str = ""
    topic_ids: list[str] = Field(default_factory=list)
    missing_prerequisites: list[PrerequisiteRef] = Field(default_factory=list)


class KnowledgeCheckData(CurriculumSchema):
    id: str
    topic_id: str
    session_id: str
    revision_id: str
    rubric: dict[str, JsonValue]
    result: dict[str, JsonValue]
    created_at: datetime


class PracticeActivityData(CurriculumSchema):
    id: str
    version: str
    topic_id: str
    kind: Literal["choice", "short_answer", "reflection"]
    prompt: str
    choices: list[str] | None = None
    hint: str | None = None
    explanation: str | None = None


class PracticeDraftRequest(CurriculumSchema):
    activity_id: str = Field(min_length=1, max_length=64)
    activity_version: str = Field(min_length=1, max_length=32)
    draft: str = Field(default="", max_length=10000)
    selected_choice: str | None = Field(default=None, max_length=256)


class PracticeDraftData(CurriculumSchema):
    topic_id: str
    activity_id: str
    activity_version: str
    draft: str
    selected_choice: str | None = None
    updated_at: datetime


class PracticeAttemptData(CurriculumSchema):
    id: str
    attempt_id: str
    attempt_number: int
    activity_id: str
    activity_version: str
    answer: str | None = None
    selected_choice: str | None = None
    correct: bool | None = None
    feedback: str
    explanation: str | None = None
    can_retry: bool = True
    next_action: Literal["retry", "continue", "review"] = "continue"
    submitted_at: datetime


class PracticeStateData(CurriculumSchema):
    topic_id: str
    activity: PracticeActivityData
    draft: PracticeDraftData | None = None
    attempts_count: int = 0
    latest_attempt: PracticeAttemptData | None = None
    checks: list[KnowledgeCheckData] = Field(default_factory=list)


class CheckRequest(CurriculumSchema):
    session_id: str | None = None
    activity_id: str | None = Field(default=None, max_length=64)
    activity_version: str | None = Field(default=None, max_length=32)
    attempt_id: str | None = Field(default=None, max_length=64)
    answer: str | None = Field(default=None, max_length=4000)
    selected_choice: str | None = Field(default=None, max_length=256)
    draft: str | None = Field(default=None, max_length=10000)
    is_draft: bool = False


class TopicResourceView(CurriculumSchema):
    source: SourceData
    rationale: str
    order: int


class TopicBrief(CurriculumSchema):
    item: CurriculumItemData
    resources: list[TopicResourceView]
    prerequisites: list[CurriculumItemData]
    progress: TopicProgressData
    default_chat_id: str | None = None
    latest_check: KnowledgeCheckData | None = None
    saved_lesson_content: str | None = None
    practice_activity: PracticeActivityData | None = None
    gate: TopicGateState | None = None
    missing_prerequisites: list[PrerequisiteRef] = Field(default_factory=list)
    self_assessment: TopicSelfAssessmentData | None = None


class CurriculumTopicOriginData(CurriculumSchema):
    topic_id: str
    creation_revision_id: str
    source_workspace_id: str | None
    source_chat_id: str | None
    source_node_id: str | None
    source_title: str
    source_excerpt: str
    unavailable: bool = False


class ForkedFrom(CurriculumSchema):
    """Durable provenance of a private copy saved from a public roadmap."""

    template_id: str = Field(min_length=1, max_length=64)
    slug: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=180)
    snapshot_version: str = Field(min_length=1, max_length=32)


class CurriculumView(CurriculumSchema):
    roadmap_id: str
    workspace_id: str
    can_write: bool = False
    is_owner: bool = False
    canvas_anchor_chat_id: str
    revision_id: str
    profile: LearningProfile
    candidate: CurriculumCandidate
    sources: list[SourceData] = Field(max_length=600)
    progress: dict[str, TopicProgressData]
    validation: ValidationReport
    origins: list[CurriculumTopicOriginData] = Field(default_factory=list)
    gates: dict[str, TopicGateState] = Field(default_factory=dict)
    forked_from: ForkedFrom | None = None


class TopicSessionData(CurriculumSchema):
    id: str
    chat_id: str
    topic_id: str
    revision_id: str
    is_new: bool
    archived: bool = False
    topic_title: str | None = None
    progress: TopicProgressData | None = None
    checks: list[KnowledgeCheckData] = Field(default_factory=list, max_length=100)
    lesson_start_state: Literal["pending", "started", "completed", "interrupted"]


class TopicSessionSummary(CurriculumSchema):
    id: str
    chat_id: str
    topic_id: str
    revision_id: str
    title: str
    is_primary: bool
    archived: bool = False
    lesson_start_state: Literal["pending", "started", "completed", "interrupted"]
    created_at: datetime
    updated_at: datetime


class TopicSessionHistory(CurriculumSchema):
    sessions: list[TopicSessionSummary]


class DailyScheduleEntry(CurriculumSchema):
    topic_id: str
    minutes: int = Field(ge=1)
    sequence: int = Field(ge=0)


class DailyScheduleDay(CurriculumSchema):
    day: int = Field(ge=1)
    date: date
    minutes: int = Field(ge=1)
    entries: list[DailyScheduleEntry]


class DailyScheduleTopic(CurriculumSchema):
    topic_id: str
    unlock_day: int = Field(ge=1)
    unlock_date: date
    minutes: int = Field(ge=1)


class DailyScheduleData(CurriculumSchema):
    days: list[DailyScheduleDay]
    topics: list[DailyScheduleTopic]


class DailyPlanTopicData(CurriculumSchema):
    topic_id: str
    title: str
    brief: str
    day: int = Field(ge=1)
    date: date
    minutes: int = Field(ge=1)
    status: Literal["not_started", "in_progress", "completed"] = "not_started"
    unlocked: bool
    overdue: bool = False


class DailyPlanEntryData(CurriculumSchema):
    topic_id: str
    title: str
    minutes: int = Field(ge=1)
    sequence: int = Field(ge=0)
    status: Literal["not_started", "in_progress", "completed"] = "not_started"
    unlocked: bool


class DailyPlanDayData(CurriculumSchema):
    day: int = Field(ge=1)
    date: date
    minutes: int = Field(ge=1)
    locked: bool
    entries: list[DailyPlanEntryData]


class DailyPlanData(CurriculumSchema):
    roadmap_id: str
    revision_id: str
    start_date: date
    target_date: date
    daily_minutes: int
    total_days: int = Field(ge=1)
    today: date
    today_day: int = Field(ge=1)
    effective_day: int = Field(ge=1)
    catch_up_through_day: int = Field(ge=0)
    fully_unlocked: bool
    can_catch_up: bool
    today_lessons: list[DailyPlanTopicData]
    overdue_lessons: list[DailyPlanTopicData]
    topics: list[DailyPlanTopicData]
    days: list[DailyPlanDayData]
