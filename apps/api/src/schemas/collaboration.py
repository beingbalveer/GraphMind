from typing import Any, Dict, List, Literal, Optional

from pydantic import Field
from schemas.flashcard import BaseSchema

CollabKind = Literal["conversation", "curriculum"]


class CollaborationOp(BaseSchema):
    op_id: str = Field(min_length=1, max_length=128)
    actor_id: str = Field(default="", max_length=128)
    clock: int = Field(ge=0, le=9_007_199_254_740_991)
    type: Literal["set", "delete"] = "set"
    field: str = Field(min_length=1, max_length=256)
    value: Any = None


class CollaborationPresenceCursor(BaseSchema):
    x: float
    y: float


class CollaborationPresencePeer(BaseSchema):
    connection_id: str
    user_id: str
    display_name: str
    role: str
    cursor: Optional[CollaborationPresenceCursor] = None
    typing: bool = False
    focus_node_id: Optional[str] = None


class CollaborationPresenceUpdate(BaseSchema):
    cursor: Optional[CollaborationPresenceCursor] = None
    typing: Optional[bool] = None
    focus_node_id: Optional[str] = Field(default=None, max_length=128)


class CollaborationSnapshotResponse(BaseSchema):
    workspace_id: str
    chat_id: str
    kind: CollabKind
    revision: int = 0
    state: Dict[str, Any] = Field(default_factory=dict)
    ops: List[CollaborationOp] = Field(default_factory=list)
    peers: List[CollaborationPresencePeer] = Field(default_factory=list)
    peer_count: int = 0
    role: str
