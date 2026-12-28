from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel
from schemas.curriculum import ForkedFrom


class BaseSchema(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        from_attributes=True,
    )


# ---------------------------------------------------------
# Node Schemas
# ---------------------------------------------------------
class NodeBase(BaseSchema):
    role: str = Field(description="Role: user, assistant, or system")
    content: str = Field(default="", description="Message text content")
    highlighted_context: Optional[str] = Field(default=None, description="Sub-topic quote context")
    provider: Optional[str] = Field(default=None, description="AI Provider name")
    model: Optional[str] = Field(default=None, description="Model identifier")
    position_x: float = Field(default=0.0, description="2D Canvas X coordinate")
    position_y: float = Field(default=0.0, description="2D Canvas Y coordinate")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Metadata dictionary")


class NodeCollaborationAttribution(BaseSchema):
    """Optional deterministic attribution for collaborative branch writes."""

    actor_id: Optional[str] = Field(default=None, max_length=128)
    clock: int = Field(default=0, ge=0, le=9_007_199_254_740_991)
    op_id: Optional[str] = Field(default=None, max_length=128)


class NodeCreate(NodeBase):
    id: Optional[str] = Field(default=None, description="Optional custom node ID")
    parent_id: Optional[str] = Field(default=None, description="Parent node ID in tree")
    collaboration: Optional[NodeCollaborationAttribution] = Field(
        default=None,
        description="Deterministic branch-merge attribution used by collaboration clients",
    )


class NodePositionUpdate(BaseSchema):
    id: str = Field(description="Node ID")
    position_x: float = Field(description="New Canvas X coordinate")
    position_y: float = Field(description="New Canvas Y coordinate")


class NodeResponse(NodeBase):
    id: str
    workspace_id: str
    parent_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------
# Edge Schemas
# ---------------------------------------------------------
class EdgeBase(BaseSchema):
    source_id: str = Field(description="Source parent node ID")
    target_id: str = Field(description="Target child node ID")
    relation_type: str = Field(default="branch", description="Edge relationship type")
    highlighted_context: Optional[str] = Field(default=None, description="Sub-topic excerpt")


class EdgeCreate(EdgeBase):
    id: Optional[str] = Field(default=None, description="Optional custom edge ID")


class EdgeResponse(EdgeBase):
    id: str
    workspace_id: str
    created_at: datetime


# ---------------------------------------------------------
# Workspace Schemas
# ---------------------------------------------------------
class WorkspaceBase(BaseSchema):
    name: str = Field(default="Untitled Workspace", description="Workspace display title")
    description: Optional[str] = Field(default=None, description="Workspace description")
    viewport_x: float = Field(default=0.0, description="Canvas viewport center X")
    viewport_y: float = Field(default=0.0, description="Canvas viewport center Y")
    zoom: float = Field(default=0.85, description="Canvas viewport zoom level")


class WorkspaceCreate(BaseSchema):
    name: str = Field(default="Untitled Workspace", description="Workspace display title")
    description: Optional[str] = Field(default=None, description="Workspace description")


class WorkspaceUpdate(BaseSchema):
    name: Optional[str] = None
    description: Optional[str] = None
    viewport_x: Optional[float] = None
    viewport_y: Optional[float] = None
    zoom: Optional[float] = None


class WorkspaceCurriculumSummary(BaseSchema):
    roadmap_id: str = Field(description="Roadmap ID associated with workspace")
    revision_id: Optional[str] = Field(default=None, description="Active curriculum revision ID")
    title: str = Field(description="Curriculum title")
    status: str = Field(default="active", description="Curriculum status")
    total_topics: int = Field(default=0, description="Total active topics in curriculum")
    completed_topics: int = Field(default=0, description="Topics completed by requesting learner")
    progress_percent: float = Field(default=0.0, description="Percentage of curriculum completed")
    source_snapshot_ref: Optional[str] = Field(default=None, description="Template snapshot version reference")
    forked_from: Optional[ForkedFrom] = Field(
        default=None, description="Public roadmap provenance when this workspace is a forked copy"
    )
    origin_job_id: Optional[str] = Field(default=None, description="Original generation job ID if generated")
    updated_at: Optional[datetime] = None


class WorkspaceResponse(WorkspaceBase):
    id: str
    created_at: datetime
    updated_at: datetime
    node_count: Optional[int] = Field(default=0, description="Total nodes in workspace")
    curriculum: Optional[WorkspaceCurriculumSummary] = Field(
        default=None, description="Curriculum projection if workspace is a learning roadmap"
    )


class WorkspaceListResponse(BaseSchema):
    workspaces: List[WorkspaceResponse]
    total: int


class GraphSnapshotResponse(BaseSchema):
    workspace: WorkspaceResponse
    nodes: List[NodeResponse]
    edges: List[EdgeResponse]
    root_node_id: Optional[str] = None
    active_node_id: Optional[str] = None


class SemanticSearchRequest(BaseSchema):
    query: str = Field(..., description="Natural language semantic search query")
    top_k: int = Field(default=5, ge=1, le=50, description="Max results to return")
    min_similarity: float = Field(
        default=0.3, ge=0.0, le=1.0, description="Minimum cosine similarity threshold"
    )


class GraphDeltaUpdateRequest(BaseSchema):
    workspace_update: Optional[WorkspaceUpdate] = None
    moved_nodes: Optional[List[NodePositionUpdate]] = None


class ChatTopicAssociation(BaseSchema):
    session_id: str
    topic_id: str
    title: str
    archived: bool = False


class ChatSummary(BaseSchema):
    id: str = Field(description="Root node ID of the conversation tree")
    workspace_id: str
    title: str = Field(description="Title of the conversation tree")
    node_count: int = Field(default=0, description="Total nodes in this conversation tree")
    created_at: datetime
    updated_at: datetime
    active_node_id: Optional[str] = None
    pinned: bool = Field(default=False, description="Whether this chat is pinned to top")
    topic_association: Optional[ChatTopicAssociation] = None


class ChatListResponse(BaseSchema):
    workspace_id: str
    chats: List[ChatSummary]
    total: int


class SearchNodeHit(BaseSchema):
    """
    Permission-scoped semantic result for a graph node.

    ``chat_id`` is the conversation root the node belongs to, so the client can
    open the node through its canonical ``/w/{workspaceId}/chat/{chatId}?node=``
    deep link instead of a workspace-wide guess.
    """

    node_id: str
    chat_id: str
    role: str
    content: str
    highlighted_context: Optional[str] = None
    similarity_score: float = Field(..., ge=0.0, le=1.0)
    created_at: str
    metadata: Dict[str, Any] = Field(default_factory=dict)


class SearchFileHit(BaseSchema):
    """
    Permission-scoped hybrid retrieval result for a workspace file chunk.
    """

    file_id: str
    filename: str
    chunk_id: str
    chunk_index: int
    snippet: str
    page_number: Optional[int] = None
    section_header: Optional[str] = None
    score: float = Field(..., ge=0.0)


class WorkspaceSearchResponse(BaseSchema):
    """
    Inventory-backed, unified workspace search projection (nodes + files).
    """

    workspace_id: str
    query: str
    nodes: List[SearchNodeHit] = Field(default_factory=list)
    files: List[SearchFileHit] = Field(default_factory=list)
    total_nodes: int = Field(default=0, description="Number of node matches returned")
    total_files: int = Field(default=0, description="Number of file chunk matches returned")
