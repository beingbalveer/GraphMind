from datetime import datetime
from typing import List, Literal, Optional

from pydantic import Field
from schemas.workspace import BaseSchema, NodeResponse


class RelatedConceptSuggestion(BaseSchema):
    """Ghost-node suggestion for an unexplored concept related to a response."""

    id: str = Field(description="Stable suggestion identifier: catalog:<id> or workspace:<concept_id>")
    concept_id: Optional[str] = Field(
        default=None, description="Canonical domain concept ID or workspace concept ID"
    )
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=4000)
    domain: Optional[str] = Field(default=None, max_length=255)
    source: Literal["catalog", "workspace"]
    similarity_score: float = Field(..., ge=0.0, le=1.0)
    suggested_prompt: str = Field(min_length=1, max_length=1000)
    rationale: Optional[str] = Field(default=None, max_length=1000)


class RelatedConceptsResponse(BaseSchema):
    workspace_id: str
    node_id: str
    available: bool = True
    reason: Optional[str] = None
    suggestions: List[RelatedConceptSuggestion] = Field(default_factory=list)


class AcceptRelatedConceptRequest(BaseSchema):
    node_id: str = Field(min_length=1, max_length=64)
    suggestion_id: str = Field(min_length=1, max_length=255)


class AcceptRelatedConceptResponse(BaseSchema):
    node: NodeResponse
    suggestion_id: str
    concept_name: str


class CrossWorkspaceMatch(BaseSchema):
    workspace_id: str
    workspace_name: str
    concept_name: str
    match_type: Literal["concept", "title"]
    node_id: Optional[str] = None
    chat_id: Optional[str] = None


class CrossWorkspaceResponse(BaseSchema):
    workspace_id: str
    query: Optional[str] = None
    matches: List[CrossWorkspaceMatch] = Field(default_factory=list)


class EnrichNodeRequest(BaseSchema):
    node_id: str = Field(min_length=1, max_length=64)


class WebSourceReference(BaseSchema):
    title: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=1, max_length=1000)
    snippet: str = Field(default="", max_length=500)


class EnrichNodeResponse(BaseSchema):
    workspace_id: str
    source_node_id: str
    node: NodeResponse
    sources: List[WebSourceReference] = Field(default_factory=list)
    provider: str
    searched_at: Optional[datetime] = None
