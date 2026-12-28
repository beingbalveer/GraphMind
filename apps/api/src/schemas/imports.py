"""Import result contracts for FEATURE_RESEARCH §7.5 (Import & Export Ecosystem)."""

from typing import Any, Dict, List, Optional

from pydantic import Field
from schemas.workspace import BaseSchema


class ImportProvenance(BaseSchema):
    kind: str = Field(description="youtube, article, github_readme or document")
    title: str
    source_url: Optional[str] = None
    filename: Optional[str] = None
    fetched_at: str
    chunk_count: int = 0
    extraction_method: str
    source_type: Optional[str] = None


class ImportResultResponse(BaseSchema):
    workspace_id: str
    root_node_id: str
    kind: str
    title: str
    provenance: Dict[str, Any]
    created_nodes: int
    created_edges: int
    created_concepts: int
    chunk_count: int
    warnings: List[str] = Field(default_factory=list)
    extraction_method: str
