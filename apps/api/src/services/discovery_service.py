import math
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional, Sequence, Set, Tuple

import structlog
from ai_core.base import BaseEmbeddingProvider
from ai_core.providers import get_embedding_provider
from ai_core.providers.mock_embedding import MockEmbeddingProvider
from config import get_settings
from models.workspace import ConceptModel, NodeModel, Workspace, node_concepts
from schemas.discovery import (
    AcceptRelatedConceptResponse,
    CrossWorkspaceMatch,
    CrossWorkspaceResponse,
    EnrichNodeResponse,
    RelatedConceptsResponse,
    RelatedConceptSuggestion,
    WebSourceReference,
)
from schemas.mastery import ConceptCreate, ConceptUpdate
from schemas.workspace import NodeCreate, NodeResponse
from services.curator_service import DOMAIN_CONCEPTS_CATALOG, CuratorService, DomainConcept
from services.mastery_service import MasteryService
from services.roadmap.search import (
    GeminiSearchBackend,
    SearchBackend,
    SearchError,
    SearchResponse,
)
from services.workspace_service import WorkspaceService
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()

MAX_RELATED_SUGGESTIONS = 5
MAX_CROSS_WORKSPACE_MATCHES = 5
MAX_WEB_SOURCES = 5

NextAction = Literal["retry", "new_run", "answer", "configure_search"]

_STOP_WORDS = {
    "about",
    "after",
    "again",
    "also",
    "and",
    "are",
    "but",
    "can",
    "concept",
    "concepts",
    "does",
    "for",
    "from",
    "have",
    "how",
    "into",
    "its",
    "more",
    "not",
    "that",
    "the",
    "their",
    "them",
    "then",
    "there",
    "these",
    "they",
    "this",
    "those",
    "use",
    "using",
    "what",
    "when",
    "where",
    "which",
    "with",
    "your",
}


class DiscoveryError(Exception):
    """Domain error with an HTTP status; routers map it to a stable response."""

    def __init__(self, code: str, message: str, *, status_code: int = 400) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class DiscoverySearchError(Exception):
    """Honest web-search failure that maps onto the shared structured error body."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        recoverable: bool = True,
        next_action: NextAction = "retry",
    ) -> None:
        self.code = code
        self.message = message
        self.recoverable = recoverable
        self.next_action = next_action
        super().__init__(message)


@dataclass
class _RelatedCandidate:
    id: str
    concept_id: Optional[str]
    name: str
    description: str
    domain: Optional[str]
    source: Literal["catalog", "workspace"]
    aliases: List[str] = field(default_factory=list)
    prerequisites: List[str] = field(default_factory=list)
    domain_concept_id: Optional[str] = None
    embedding: Optional[List[float]] = None
    metadata: Dict[str, object] = field(default_factory=dict)


def _normalize_space(value: str) -> str:
    return " ".join((value or "").split()).strip()


def _normalize_term(value: str) -> str:
    return _normalize_space(value).lower()


def _tokens(value: str) -> Set[str]:
    tokens: Set[str] = set()
    for raw in re.findall(r"[a-z0-9]+", (value or "").lower()):
        if len(raw) < 3 or raw in _STOP_WORDS:
            continue
        if len(raw) > 4 and raw.endswith("s"):
            raw = raw[:-1]
        tokens.add(raw)
    return tokens


def _mentions(text_lower: str, phrase: str) -> bool:
    phrase_lower = _normalize_term(phrase)
    if not phrase_lower:
        return False
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase_lower)}(?![a-z0-9])", text_lower) is not None


def _cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if not left or not right:
        return 0.0
    size = min(len(left), len(right))
    if size == 0:
        return 0.0
    dot = sum(float(left[i]) * float(right[i]) for i in range(size))
    norm_left = math.sqrt(sum(float(left[i]) ** 2 for i in range(size)))
    norm_right = math.sqrt(sum(float(right[i]) ** 2 for i in range(size)))
    if norm_left == 0.0 or norm_right == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_left * norm_right)))


def _is_test_environment() -> bool:
    return os.getenv("ENVIRONMENT") == "test" or "pytest" in sys.modules


def build_search_backend() -> SearchBackend:
    """Resolve the configured web-grounding backend without ever calling it eagerly."""
    settings = get_settings()
    if _is_test_environment():
        # Tests must never trigger live paid search; inject a fake backend instead.
        api_key = ""
    else:
        api_key = (
            settings.GEMINI_API_KEY
            or os.getenv("GEMINI_API_KEY")
            or settings.GOOGLE_API_KEY
            or os.getenv("GOOGLE_API_KEY")
            or ""
        )
    return GeminiSearchBackend(api_key, settings.ROADMAP_SEARCH_MODEL)


class DiscoveryService:
    """Smart Discovery: related ghost concepts, cross-workspace linking, and web enrichment."""

    def __init__(
        self,
        *,
        embedding_provider: Optional[BaseEmbeddingProvider] = None,
        search_backend: Optional[SearchBackend] = None,
    ) -> None:
        self._embedding_provider = embedding_provider
        self._search_backend = search_backend

    def _resolve_embedding_provider(self) -> Optional[BaseEmbeddingProvider]:
        if self._embedding_provider is not None:
            return self._embedding_provider
        try:
            provider = get_embedding_provider()
        except Exception as error:  # pragma: no cover - defensive provider guard
            logger.warning("Embedding provider unavailable for smart discovery", error=str(error))
            return None
        if isinstance(provider, MockEmbeddingProvider):
            explicit_mock = (
                (os.getenv("DEFAULT_EMBEDDING_PROVIDER") or "").strip().lower() == "mock"
                or (os.getenv("DEFAULT_PROVIDER") or "").strip().lower() == "mock"
            )
            if not _is_test_environment() and not explicit_mock:
                # Never present deterministic mock-derived suggestions as production evidence.
                return None
        return provider

    async def _embed_texts(
        self,
        provider: BaseEmbeddingProvider,
        texts: List[str],
    ) -> Optional[List[List[float]]]:
        if not texts:
            return []
        try:
            result = await provider.embed(texts)
        except Exception as error:
            logger.warning("Embedding generation unavailable for smart discovery", error=str(error))
            return None
        embeddings = [list(vector) for vector in result.embeddings]
        if len(embeddings) != len(texts) or any(not vector for vector in embeddings):
            return None
        return embeddings

    async def _get_node(
        self,
        db: AsyncSession,
        workspace_id: str,
        node_id: str,
    ) -> NodeModel:
        node = await db.get(NodeModel, node_id)
        if node is None or node.workspace_id != workspace_id:
            raise DiscoveryError(
                "NODE_NOT_FOUND",
                f"Node '{node_id}' was not found in this workspace.",
                status_code=404,
            )
        return node

    async def _linked_concepts(
        self, db: AsyncSession, workspace_id: str, node_id: str
    ) -> List[ConceptModel]:
        rows = await db.execute(
            select(ConceptModel)
            .join(node_concepts, ConceptModel.id == node_concepts.c.concept_id)
            .where(
                node_concepts.c.node_id == node_id,
                ConceptModel.workspace_id == workspace_id,
            )
        )
        return list(rows.scalars().all())

    def _candidate_from_catalog(self, concept: DomainConcept) -> _RelatedCandidate:
        return _RelatedCandidate(
            id=f"catalog:{concept.id}",
            concept_id=concept.id,
            name=concept.name,
            description=concept.description,
            domain=concept.domain,
            source="catalog",
            aliases=list(concept.aliases),
            prerequisites=list(concept.prerequisites),
            domain_concept_id=concept.id,
        )

    def _candidate_from_workspace_concept(
        self, concept: ConceptModel, matched: Optional[DomainConcept]
    ) -> _RelatedCandidate:
        metadata = dict(concept.metadata_payload or {})
        domain = metadata.get("domain") if isinstance(metadata.get("domain"), str) else None
        if not domain and matched is not None:
            domain = matched.domain
        aliases = list(matched.aliases) if matched is not None else []
        prerequisites = list(matched.prerequisites) if matched is not None else []
        return _RelatedCandidate(
            id=f"workspace:{concept.id}",
            concept_id=concept.id,
            name=concept.name,
            description=concept.description or "",
            domain=domain,
            source="workspace",
            aliases=aliases,
            prerequisites=prerequisites,
            domain_concept_id=matched.id if matched is not None else None,
            embedding=list(concept.embedding) if concept.embedding is not None else None,
            metadata=metadata,
        )

    def _relatedness_boost(
        self,
        candidate: _RelatedCandidate,
        *,
        current_domain_ids: Set[str],
        active_domain_ids: Set[str],
        current_domains: Set[str],
        active_domains: Set[str],
    ) -> float:
        candidate_dc_id = candidate.domain_concept_id
        focus_ids = current_domain_ids or active_domain_ids
        if candidate_dc_id:
            candidate_domain_concept = CuratorService.get_domain_graph().get(candidate_dc_id)
            prereqs = set(candidate_domain_concept.prerequisites) if candidate_domain_concept else set()
            if candidate_dc_id in focus_ids:
                return 0.0
            if current_domain_ids:
                # Direct prerequisite/downstream relationship with the current topic.
                for focus_id in current_domain_ids:
                    focus_dc = CuratorService.get_domain_graph().get(focus_id)
                    if focus_dc is None:
                        continue
                    if focus_id in prereqs or candidate_dc_id in focus_dc.prerequisites:
                        return 1.0
            if candidate.domain and candidate.domain in current_domains:
                return 0.6
            if candidate.domain and candidate.domain in active_domains:
                return 0.45
            if prerequisites := candidate.prerequisites:
                if any(prereq in active_domain_ids for prereq in prerequisites):
                    return 0.4
            return 0.0
        # Workspace concepts without a catalog match rely on lexical/domain overlap.
        if candidate.domain and candidate.domain in current_domains:
            return 0.4
        if candidate.domain and candidate.domain in active_domains:
            return 0.25
        return 0.0

    async def get_related_concepts(
        self,
        db: AsyncSession,
        workspace_id: str,
        *,
        node_id: str,
        limit: int = MAX_RELATED_SUGGESTIONS,
    ) -> RelatedConceptsResponse:
        node = await self._get_node(db, workspace_id, node_id)
        bounded_limit = max(1, min(int(limit), MAX_RELATED_SUGGESTIONS))

        source_text = _normalize_space(
            " ".join(part for part in [node.highlighted_context or "", node.content or ""] if part)
        )[:12000]
        source_lower = source_text.lower()
        source_tokens = _tokens(source_text)

        workspace_concepts = list(
            (
                await db.scalars(
                    select(ConceptModel).where(ConceptModel.workspace_id == workspace_id)
                )
            ).all()
        )
        linked_concepts = await self._linked_concepts(db, workspace_id, node_id)
        linked_names = {_normalize_term(concept.name) for concept in linked_concepts}
        linked_ids = {concept.id for concept in linked_concepts}

        catalog_by_id = CuratorService.get_domain_graph()
        workspace_concept_domains: Dict[str, DomainConcept] = {}
        for concept in workspace_concepts:
            matched = CuratorService.find_matching_domain_concept(concept.name)
            if matched is not None:
                workspace_concept_domains[concept.id] = matched

        current_domain_ids: Set[str] = set()
        active_domain_ids: Set[str] = set()
        explored_names: Set[str] = set()
        existing_concept_names: Set[str] = set()
        matched_workspace_domain_ids: Set[str] = set()

        for concept in workspace_concepts:
            existing_concept_names.add(_normalize_term(concept.name))
            matched = workspace_concept_domains.get(concept.id)
            if matched is not None:
                matched_workspace_domain_ids.add(matched.id)
            is_explored = (
                concept.mastery_level != "unexplored"
                or concept.confidence_score > 0
                or concept.times_quizzed > 0
            )
            if is_explored:
                explored_names.add(_normalize_term(concept.name))
                if matched is not None:
                    active_domain_ids.add(matched.id)
            if concept.id in linked_ids:
                explored_names.add(_normalize_term(concept.name))
                if matched is not None:
                    current_domain_ids.add(matched.id)

        for concept_name in linked_names:
            for domain_concept in DOMAIN_CONCEPTS_CATALOG:
                if domain_concept.name.lower() == concept_name or any(
                    _mentions(concept_name, alias) for alias in domain_concept.aliases
                ):
                    current_domain_ids.add(domain_concept.id)

        for domain_concept in DOMAIN_CONCEPTS_CATALOG:
            if _mentions(source_lower, domain_concept.name) or any(
                _mentions(source_lower, alias) for alias in domain_concept.aliases
            ):
                current_domain_ids.add(domain_concept.id)

        excluded_domain_ids = current_domain_ids | active_domain_ids
        current_domains = {
            catalog_by_id[dc_id].domain
            for dc_id in current_domain_ids
            if dc_id in catalog_by_id
        }
        active_domains = {
            catalog_by_id[dc_id].domain
            for dc_id in active_domain_ids
            if dc_id in catalog_by_id
        }

        candidates: List[_RelatedCandidate] = []
        for concept in workspace_concepts:
            normalized_name = _normalize_term(concept.name)
            if concept.id in linked_ids or normalized_name in linked_names:
                continue
            if concept.mastery_level != "unexplored":
                continue
            if normalized_name in explored_names:
                continue
            if concept.confidence_score > 0 or concept.times_quizzed > 0:
                continue
            matched_dc = workspace_concept_domains.get(concept.id)
            if matched_dc is not None and matched_dc.id in excluded_domain_ids:
                continue
            if _mentions(source_lower, concept.name):
                continue
            candidates.append(
                self._candidate_from_workspace_concept(concept, matched_dc)
            )

        for domain_concept in DOMAIN_CONCEPTS_CATALOG:
            if domain_concept.id in excluded_domain_ids:
                continue
            if domain_concept.id in matched_workspace_domain_ids:
                continue
            normalized_name = domain_concept.name.lower()
            if normalized_name in existing_concept_names or normalized_name in explored_names:
                continue
            candidates.append(self._candidate_from_catalog(domain_concept))

        if not candidates:
            logger.info(
                "No unexplored related concept candidates",
                workspace_id=workspace_id,
                node_id=node_id,
            )
            return RelatedConceptsResponse(
                workspace_id=workspace_id,
                node_id=node_id,
                available=True,
                reason=None,
                suggestions=[],
            )

        provider = self._resolve_embedding_provider()
        if provider is None:
            return RelatedConceptsResponse(
                workspace_id=workspace_id,
                node_id=node_id,
                available=False,
                reason="embedding_unavailable",
                suggestions=[],
            )

        embed_inputs: List[str] = []
        source_embedding_index: Optional[int] = None
        source_embedding: Optional[List[float]] = None
        if node.embedding is not None and len(node.embedding) > 0:
            source_embedding = [float(value) for value in node.embedding]
        else:
            source_embedding_index = len(embed_inputs)
            embed_inputs.append(source_text[:4000] or node.content or node_id)

        candidate_embedding_indices: List[Optional[int]] = []
        for candidate in candidates:
            if candidate.embedding is not None and len(candidate.embedding) > 0:
                candidate_embedding_indices.append(None)
            else:
                candidate_embedding_indices.append(len(embed_inputs))
                embed_inputs.append(f"{candidate.name}. {candidate.description}".strip())

        embeddings = await self._embed_texts(provider, embed_inputs)
        if embeddings is None:
            return RelatedConceptsResponse(
                workspace_id=workspace_id,
                node_id=node_id,
                available=False,
                reason="embedding_unavailable",
                suggestions=[],
            )

        if source_embedding is None and source_embedding_index is not None:
            source_embedding = embeddings[source_embedding_index]
        if not source_embedding:
            return RelatedConceptsResponse(
                workspace_id=workspace_id,
                node_id=node_id,
                available=False,
                reason="embedding_unavailable",
                suggestions=[],
            )

        scored: List[Tuple[float, _RelatedCandidate]] = []
        for candidate, embedding_index in zip(candidates, candidate_embedding_indices):
            candidate_embedding = (
                candidate.embedding
                if embedding_index is None
                else embeddings[embedding_index]
            )
            if not candidate_embedding:
                continue
            cosine = _cosine_similarity(source_embedding, candidate_embedding)
            semantic_score = (cosine + 1.0) / 2.0
            candidate_terms_text = " ".join(
                [
                    candidate.name,
                    candidate.domain or "",
                    candidate.description,
                    " ".join(candidate.aliases),
                ]
            )
            candidate_tokens = _tokens(candidate_terms_text)
            shared_tokens = source_tokens & candidate_tokens
            lexical_score = (
                len(shared_tokens) / len(candidate_tokens) if candidate_tokens else 0.0
            )
            relatedness = self._relatedness_boost(
                candidate,
                current_domain_ids=current_domain_ids,
                active_domain_ids=active_domain_ids,
                current_domains=current_domains,
                active_domains=active_domains,
            )
            score = 0.35 * semantic_score + 0.30 * lexical_score + 0.35 * relatedness
            score = max(0.0, min(1.0, score))
            scored.append((score, candidate))

        scored.sort(key=lambda item: (-item[0], item[1].name.lower(), item[1].id))
        suggestions: List[RelatedConceptSuggestion] = []
        for score, candidate in scored[:bounded_limit]:
            rationale_parts = []
            if candidate.domain:
                rationale_parts.append(candidate.domain)
            if candidate.source == "workspace":
                rationale_parts.append("tracked as unexplored in this workspace")
            suggestions.append(
                RelatedConceptSuggestion(
                    id=candidate.id,
                    concept_id=candidate.concept_id,
                    name=candidate.name,
                    description=candidate.description,
                    domain=candidate.domain,
                    source=candidate.source,
                    similarity_score=round(score, 4),
                    suggested_prompt=f"Help me explore {candidate.name}.",
                    rationale=" · ".join(rationale_parts) if rationale_parts else None,
                )
            )

        logger.info(
            "Computed related concept suggestions",
            workspace_id=workspace_id,
            node_id=node_id,
            suggestions=len(suggestions),
        )
        return RelatedConceptsResponse(
            workspace_id=workspace_id,
            node_id=node_id,
            available=True,
            reason=None,
            suggestions=suggestions,
        )

    async def _resolve_suggestion(
        self,
        db: AsyncSession,
        workspace_id: str,
        suggestion_id: str,
    ) -> Tuple[str, str, Optional[str], Optional[str], Optional[str], Literal["catalog", "workspace"]]:
        if suggestion_id.startswith("catalog:"):
            concept_key = suggestion_id.split(":", 1)[1]
            domain_concept = CuratorService.get_domain_graph().get(concept_key)
            if domain_concept is None:
                raise DiscoveryError(
                    "SUGGESTION_NOT_FOUND",
                    f"Related concept suggestion '{suggestion_id}' was not found.",
                    status_code=404,
                )
            return (
                domain_concept.name,
                domain_concept.description,
                domain_concept.domain,
                domain_concept.id,
                None,
                "catalog",
            )
        if suggestion_id.startswith("workspace:"):
            concept_key = suggestion_id.split(":", 1)[1]
            concept = await db.scalar(
                select(ConceptModel).where(
                    ConceptModel.id == concept_key,
                    ConceptModel.workspace_id == workspace_id,
                )
            )
            if concept is None:
                raise DiscoveryError(
                    "SUGGESTION_NOT_FOUND",
                    f"Related concept suggestion '{suggestion_id}' was not found.",
                    status_code=404,
                )
            matched = CuratorService.find_matching_domain_concept(concept.name)
            metadata = concept.metadata_payload or {}
            domain = metadata.get("domain") if isinstance(metadata.get("domain"), str) else None
            if not domain and matched is not None:
                domain = matched.domain
            return (
                concept.name,
                concept.description or "",
                domain,
                concept.id,
                matched.id if matched is not None else None,
                "workspace",
            )
        raise DiscoveryError(
            "SUGGESTION_NOT_FOUND",
            f"Related concept suggestion '{suggestion_id}' was not found.",
            status_code=404,
        )

    async def accept_related_concept(
        self,
        db: AsyncSession,
        workspace_id: str,
        *,
        node_id: str,
        suggestion_id: str,
    ) -> AcceptRelatedConceptResponse:
        source_node = await self._get_node(db, workspace_id, node_id)
        (
            name,
            description,
            domain,
            concept_key,
            domain_concept_id,
            source,
        ) = await self._resolve_suggestion(db, workspace_id, suggestion_id)

        metadata: Dict[str, object] = {
            "origin": "discovery_related",
            "suggestionId": suggestion_id,
            "conceptName": name,
            "sourceNodeId": source_node.id,
            "source": source,
        }
        if concept_key:
            metadata["conceptId"] = concept_key
        if domain:
            metadata["domain"] = domain

        created = await WorkspaceService.add_node_and_edge(
            db,
            workspace_id,
            NodeCreate(
                parent_id=source_node.id,
                role="user",
                content=f"Help me explore {name}.",
                metadata=metadata,
            ),
        )

        concept_metadata: Dict[str, object] = {
            "origin": "discovery_related",
            "source_node_id": source_node.id,
        }
        if domain:
            concept_metadata["domain"] = domain
        if domain_concept_id:
            concept_metadata["domain_concept_id"] = domain_concept_id
        concept_response = await MasteryService.create_or_get_concept(
            db,
            workspace_id=workspace_id,
            data=ConceptCreate(
                name=name,
                description=description or None,
                mastery_level="explored",
                confidence_score=0.0,
                node_ids=[created.id],
                metadata=concept_metadata,
            ),
        )
        if concept_response.mastery_level == "unexplored":
            await MasteryService.update_concept(
                db,
                concept_response.id,
                ConceptUpdate(mastery_level="explored"),
            )
        await db.flush()

        logger.info(
            "Accepted related concept suggestion",
            workspace_id=workspace_id,
            node_id=source_node.id,
            created_node_id=created.id,
            suggestion_id=suggestion_id,
        )
        return AcceptRelatedConceptResponse(
            node=created,
            suggestion_id=suggestion_id,
            concept_name=name,
        )

    def _node_topic(self, node: NodeModel) -> str:
        if node.highlighted_context and node.highlighted_context.strip():
            return _normalize_space(node.highlighted_context)[:160]
        metadata = node.metadata_payload or {}
        title = metadata.get("title")
        if isinstance(title, str) and title.strip():
            return _normalize_space(title)[:160]
        content = _normalize_space(node.content or "")
        if not content:
            return ""
        first_line = content.splitlines()[0] if content else content
        return first_line[:160]

    def _term_matches(self, term_normalized: str, term_tokens: Set[str], candidate: str) -> bool:
        candidate_normalized = _normalize_term(candidate)
        if not candidate_normalized:
            return False
        if candidate_normalized == term_normalized:
            return True
        # Match whole tokens/phrases only, in both directions, so "Data" never matches
        # "metadata" while "React Hooks" still matches "React Hooks in Python".
        if _mentions(term_normalized, candidate_normalized):
            return True
        if _mentions(candidate_normalized, term_normalized):
            return True
        candidate_tokens = _tokens(candidate_normalized)
        if not candidate_tokens or not term_tokens:
            return False
        return candidate_tokens.issubset(term_tokens) or term_tokens.issubset(candidate_tokens)

    async def get_cross_workspace_matches(
        self,
        db: AsyncSession,
        workspace_id: str,
        *,
        owner_id: str,
        node_id: Optional[str] = None,
        query: Optional[str] = None,
    ) -> CrossWorkspaceResponse:
        terms: List[str] = []
        if query and query.strip():
            terms.append(_normalize_space(query))
        if node_id:
            node = await self._get_node(db, workspace_id, node_id)
            if node.highlighted_context and node.highlighted_context.strip():
                terms.append(_normalize_space(node.highlighted_context))
            metadata = node.metadata_payload or {}
            title = metadata.get("title")
            if isinstance(title, str) and title.strip():
                terms.append(_normalize_space(title))
            linked = await self._linked_concepts(db, workspace_id, node_id)
            for concept in linked:
                terms.append(_normalize_space(concept.name))
            if not terms:
                snippet = _normalize_space(node.content or "")
                if snippet:
                    terms.append(snippet[:2000])

        normalized_terms = list(
            dict.fromkeys(term for term in (_normalize_term(value) for value in terms) if term)
        )
        if not normalized_terms:
            return CrossWorkspaceResponse(workspace_id=workspace_id, query=query, matches=[])

        term_token_pairs = [(term, _tokens(term)) for term in normalized_terms]
        other_workspaces = list(
            (
                await db.scalars(
                    select(Workspace)
                    .where(Workspace.owner_id == owner_id, Workspace.id != workspace_id)
                    .order_by(Workspace.updated_at.desc())
                )
            ).all()
        )
        if not other_workspaces:
            return CrossWorkspaceResponse(workspace_id=workspace_id, query=query, matches=[])

        other_ids = [workspace.id for workspace in other_workspaces]
        concepts_by_workspace: Dict[str, List[ConceptModel]] = {ws_id: [] for ws_id in other_ids}
        for concept in (
            await db.scalars(
                select(ConceptModel).where(ConceptModel.workspace_id.in_(other_ids))
            )
        ).all():
            concepts_by_workspace[concept.workspace_id].append(concept)

        concept_ids = [concept.id for concepts in concepts_by_workspace.values() for concept in concepts]
        linked_node_by_concept: Dict[str, str] = {}
        if concept_ids:
            link_rows = (
                await db.execute(
                    select(node_concepts.c.concept_id, node_concepts.c.node_id)
                    .where(node_concepts.c.concept_id.in_(concept_ids))
                    .order_by(node_concepts.c.node_id.asc())
                )
            ).all()
            for concept_id, linked_node_id in link_rows:
                linked_node_by_concept.setdefault(concept_id, linked_node_id)

        nodes_by_workspace: Dict[str, List[NodeModel]] = {ws_id: [] for ws_id in other_ids}
        parent_maps: Dict[str, Dict[str, Optional[str]]] = {ws_id: {} for ws_id in other_ids}
        for node in (
            await db.scalars(
                select(NodeModel).where(NodeModel.workspace_id.in_(other_ids))
            )
        ).all():
            nodes_by_workspace[node.workspace_id].append(node)
            parent_maps[node.workspace_id][node.id] = node.parent_id

        def resolve_root(ws_id: str, target_node_id: str) -> str:
            parents = parent_maps.get(ws_id, {})
            current = target_node_id
            seen: Set[str] = set()
            while current not in seen:
                seen.add(current)
                parent = parents.get(current)
                if parent is None or parent not in parents:
                    break
                current = parent
            return current

        def matches_any_term(candidate: str) -> bool:
            for term_normalized, term_tokens in term_token_pairs:
                if self._term_matches(term_normalized, term_tokens, candidate):
                    return True
            return False

        matches: List[CrossWorkspaceMatch] = []
        seen_keys: Set[Tuple[str, Optional[str], str]] = set()

        for workspace in other_workspaces:
            if len(matches) >= MAX_CROSS_WORKSPACE_MATCHES:
                break
            for concept in concepts_by_workspace.get(workspace.id, []):
                if len(matches) >= MAX_CROSS_WORKSPACE_MATCHES:
                    break
                if not matches_any_term(concept.name):
                    continue
                linked_node_id = linked_node_by_concept.get(concept.id)
                chat_id = (
                    resolve_root(workspace.id, linked_node_id) if linked_node_id else None
                )
                key = (workspace.id, linked_node_id, concept.name)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                matches.append(
                    CrossWorkspaceMatch(
                        workspace_id=workspace.id,
                        workspace_name=workspace.name,
                        concept_name=concept.name,
                        match_type="concept",
                        node_id=linked_node_id,
                        chat_id=chat_id,
                    )
                )

            for node in nodes_by_workspace.get(workspace.id, []):
                if len(matches) >= MAX_CROSS_WORKSPACE_MATCHES:
                    break
                metadata = node.metadata_payload or {}
                title = metadata.get("title")
                node_title = title.strip() if isinstance(title, str) and title.strip() else None
                highlighted = (
                    node.highlighted_context.strip()
                    if node.highlighted_context and node.highlighted_context.strip()
                    else None
                )
                matched_label: Optional[str] = None
                for candidate in (node_title, highlighted):
                    if candidate and matches_any_term(candidate):
                        matched_label = candidate
                        break
                if not matched_label:
                    continue
                key = (workspace.id, node.id, matched_label)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                matches.append(
                    CrossWorkspaceMatch(
                        workspace_id=workspace.id,
                        workspace_name=workspace.name,
                        concept_name=matched_label,
                        match_type="title",
                        node_id=node.id,
                        chat_id=resolve_root(workspace.id, node.id),
                    )
                )

        return CrossWorkspaceResponse(
            workspace_id=workspace_id,
            query=query,
            matches=matches[:MAX_CROSS_WORKSPACE_MATCHES],
        )

    async def enrich_node(
        self,
        db: AsyncSession,
        workspace_id: str,
        *,
        node_id: str,
    ) -> EnrichNodeResponse:
        node = await self._get_node(db, workspace_id, node_id)
        topic = self._node_topic(node) or "this topic"
        query = (
            f"{topic}: recent articles, official documentation, and real-world examples"
        )[:500]

        backend = self._search_backend or build_search_backend()
        try:
            backend.require_configured()
            search_response: SearchResponse = await backend.search(query)
        except SearchError as error:
            raise DiscoverySearchError(
                error.code,
                error.error.message,
                recoverable=error.error.recoverable,
                next_action=error.error.next_action,
            ) from None
        except DiscoverySearchError:
            raise
        except Exception as error:
            logger.warning(
                "Web enrichment search failed",
                workspace_id=workspace_id,
                node_id=node_id,
                error=str(error),
            )
            raise DiscoverySearchError(
                "SEARCH_UNAVAILABLE",
                "Web search is temporarily unavailable. Retry to continue.",
                recoverable=True,
                next_action="retry",
            ) from None

        sources: List[WebSourceReference] = []
        for result in getattr(search_response, "results", [])[:MAX_WEB_SOURCES]:
            title = _normalize_space(getattr(result, "title", ""))[:200]
            url = _normalize_space(getattr(result, "url", ""))[:1000]
            snippet = _normalize_space(getattr(result, "snippet", ""))[:500]
            if not title or not url or not url.startswith(("http://", "https://")):
                continue
            sources.append(WebSourceReference(title=title, url=url, snippet=snippet))
        if not sources:
            raise DiscoverySearchError(
                "SEARCH_UNGROUNDED",
                "Search returned no usable web source candidates.",
                recoverable=True,
                next_action="retry",
            )

        content_lines = [
            f"[Web Source] {topic}",
            "",
            "Grounded web references supplied by the search backend (untrusted evidence):",
            "",
        ]
        for index, source in enumerate(sources, start=1):
            content_lines.append(f"{index}. {source.title}")
            content_lines.append(f"   {source.url}")
            if source.snippet:
                content_lines.append(f"   {source.snippet}")
        content_lines.extend(
            [
                "",
                "These web sources are untrusted evidence — verify claims before relying on them.",
            ]
        )
        metadata: Dict[str, object] = {
            "origin": "web_enrichment",
            "sourceNodeId": node.id,
            "sourceLabel": "[Web Source]",
            "trust": "untrusted_evidence",
            "untrustedEvidence": True,
            "provider": search_response.provider,
            "queries": list(search_response.queries or []),
            "searchedAt": search_response.searched_at.isoformat()
            if search_response.searched_at
            else None,
            "webSources": [source.model_dump() for source in sources],
        }
        if search_response.attribution_html:
            metadata["attributionHtml"] = search_response.attribution_html[:2000]

        created: NodeResponse = await WorkspaceService.add_node_and_edge(
            db,
            workspace_id,
            NodeCreate(
                parent_id=node.id,
                role="assistant",
                content="\n".join(content_lines),
                provider=search_response.provider,
                metadata=metadata,
            ),
        )
        logger.info(
            "Created web-grounded enrichment sub-branch",
            workspace_id=workspace_id,
            source_node_id=node.id,
            created_node_id=created.id,
            sources=len(sources),
        )
        return EnrichNodeResponse(
            workspace_id=workspace_id,
            source_node_id=node.id,
            node=created,
            sources=sources,
            provider=search_response.provider,
            searched_at=search_response.searched_at,
        )
