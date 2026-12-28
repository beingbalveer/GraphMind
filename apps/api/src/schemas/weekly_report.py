from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

WeeklyReportItemType = Literal[
    "knowledge_gap", "connection_suggestion", "shallow_exploration"
]
WeeklyReportItemStatus = Literal["open", "adopted", "linked", "explored"]
WeeklyReportAction = Literal["adopt_gap", "create_link", "explore"]


class BaseSchema(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        from_attributes=True,
    )


class StrictSchema(BaseSchema):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        from_attributes=True,
        extra="forbid",
    )


class WeeklyReportItemResponse(BaseSchema):
    id: str
    report_id: str
    type: WeeklyReportItemType
    status: WeeklyReportItemStatus
    position: int
    payload: Dict[str, Any]
    rationale: str
    acted_at: Optional[datetime] = None
    action_result: Optional[Dict[str, Any]] = None


class WeeklyReportInsightConcept(BaseSchema):
    id: str
    name: str
    domain: Optional[str] = None


class WeeklyReportInsight(BaseSchema):
    concept_a: WeeklyReportInsightConcept
    concept_b: WeeklyReportInsightConcept
    relation: str
    rationale: str


class WeeklyKnowledgeReportResponse(BaseSchema):
    id: str
    workspace_id: str
    week_start: datetime
    week_end: datetime
    generated_at: datetime
    dismissed_at: Optional[datetime] = None
    dismissed: bool
    insight: Optional[WeeklyReportInsight] = None
    items: List[WeeklyReportItemResponse]


class WeeklyReportActionRequest(StrictSchema):
    action: WeeklyReportAction


class WeeklyReportActionResponse(BaseSchema):
    item: WeeklyReportItemResponse
    result: Dict[str, Any]
