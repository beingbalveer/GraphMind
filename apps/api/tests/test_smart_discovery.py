"""BD-112 — Smart Discovery acceptance locks.

Covers FEATURE_RESEARCH §4.1 related-concept ghost suggestions with
accept-to-create, §4.2 owner-scoped cross-workspace concept linking, and §4.4
honest web-grounded ``[Web Source]`` enrichment. All tests are deterministic
and never call live providers/search: embeddings use the explicit mock provider
and web search is only exercised through an injected fake backend.
"""

import uuid
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pytest
from ai_core.base import EmbeddingResult
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.user import User, WorkspaceMember
from routers.discovery import get_discovery_service
from services.auth_service import create_access_token
from services.discovery_service import DiscoveryService
from services.roadmap.search import SearchError, SearchResponse, SearchResult


@pytest.fixture(autouse=True)
async def _clear_discovery_overrides() -> AsyncGenerator[None, None]:
    yield
    app.dependency_overrides.pop(get_discovery_service, None)


def _client(user_id: str) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"access_token": create_access_token(user_id)},
    )


class FakeSearchBackend:
    def __init__(
        self,
        results: Optional[List[SearchResult]] = None,
        error: Optional[SearchError] = None,
    ) -> None:
        self.results = results or []
        self.error = error
        self.queries: List[str] = []

    def require_configured(self) -> None:
        if self.error is not None and self.error.code == "SEARCH_NOT_CONFIGURED":
            raise self.error

    async def search(self, query: str) -> SearchResponse:
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        return SearchResponse(
            results=self.results,
            queries=[query],
            attribution_html=None,
            provider="fake_search",
            searched_at=datetime.now(timezone.utc),
        )


class FailingEmbeddingProvider:
    async def embed(
        self, texts: List[str], model_name: Optional[str] = None
    ) -> EmbeddingResult:
        raise RuntimeError("embedding provider offline")

    async def embed_query(
        self, query: str, model_name: Optional[str] = None
    ) -> List[float]:
        raise RuntimeError("embedding provider offline")


async def _create_workspace(client: AsyncClient, name: str) -> str:
    response = await client.post("/api/v1/workspaces", json={"name": name})
    assert response.status_code == 201
    return str(response.json()["id"])


async def _create_node(
    client: AsyncClient, ws_id: str, **payload: Any
) -> Dict[str, Any]:
    response = await client.post(f"/api/v1/workspaces/{ws_id}/nodes", json=payload)
    assert response.status_code == 201, response.text
    return dict(response.json())


async def _create_user(prefix: str = "discovery") -> str:
    session_factory = get_session_factory()
    user_id = f"usr_{uuid.uuid4().hex[:12]}"
    async with session_factory() as session:
        user = User(
            id=user_id,
            email=f"{prefix}_{uuid.uuid4().hex[:8]}@example.com",
            full_name=f"{prefix} user",
            provider="local",
        )
        session.add(user)
        await session.commit()
    return user_id


@pytest.mark.asyncio
async def test_related_concepts_and_accept_creates_real_node(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEFAULT_EMBEDDING_PROVIDER", "mock")
    async with _client("usr_default_admin") as client:
        ws_id = await _create_workspace(client, "Smart discovery related fixture")
        try:
            source = await _create_node(
                client,
                ws_id,
                role="assistant",
                content=(
                    "React hooks let function components manage state and side effects "
                    "with useState and useEffect."
                ),
                highlightedContext="React Hooks",
            )
            source_id = source["id"]

            # Explored concepts must never be suggested again.
            explored = await client.post(
                f"/api/v1/workspaces/{ws_id}/concepts",
                json={
                    "name": "Streaming SSR & React Suspense",
                    "description": "Already learned in this workspace.",
                    "masteryLevel": "mastered",
                },
            )
            assert explored.status_code == 201

            related = await client.get(
                f"/api/v1/workspaces/{ws_id}/discovery/related",
                params={"node_id": source_id},
            )
            assert related.status_code == 200
            payload = related.json()
            assert payload["workspaceId"] == ws_id
            assert payload["nodeId"] == source_id
            assert payload["available"] is True
            suggestions = payload["suggestions"]
            assert 3 <= len(suggestions) <= 5
            assert all(s["id"].startswith(("catalog:", "workspace:")) for s in suggestions)
            assert all(0.0 <= s["similarityScore"] <= 1.0 for s in suggestions)
            scores = [s["similarityScore"] for s in suggestions]
            assert scores == sorted(scores, reverse=True)
            names = [s["name"] for s in suggestions]
            assert "React Hooks (State & Effects Lifecycle)" not in names
            assert "Streaming SSR & React Suspense" not in names
            assert any(s["domain"] == "Modern Frontend Architecture" for s in suggestions)

            chosen = suggestions[0]
            accepted = await client.post(
                f"/api/v1/workspaces/{ws_id}/discovery/related/accept",
                json={"nodeId": source_id, "suggestionId": chosen["id"]},
            )
            assert accepted.status_code == 201, accepted.text
            accepted_payload = accepted.json()
            assert accepted_payload["suggestionId"] == chosen["id"]
            assert accepted_payload["conceptName"] == chosen["name"]
            created_node = accepted_payload["node"]
            assert created_node["role"] == "user"
            assert created_node["parentId"] == source_id
            assert created_node["content"] == f"Help me explore {chosen['name']}."
            assert created_node["metadata"]["origin"] == "discovery_related"
            assert created_node["metadata"]["sourceNodeId"] == source_id
            assert created_node["metadata"]["conceptName"] == chosen["name"]

            snapshot = await client.get(
                f"/api/v1/workspaces/{ws_id}/graph", params={"root_id": source_id}
            )
            assert snapshot.status_code == 200
            assert created_node["id"] in [n["id"] for n in snapshot.json()["nodes"]]

            concepts = await client.get(f"/api/v1/workspaces/{ws_id}/concepts")
            assert concepts.status_code == 200
            tracked = {c["name"]: c for c in concepts.json()}
            assert chosen["name"] in tracked
            assert tracked[chosen["name"]]["masteryLevel"] == "explored"
            assert created_node["id"] in tracked[chosen["name"]]["nodeIds"]

            # Once accepted/explored, the suggestion is no longer offered.
            again = await client.get(
                f"/api/v1/workspaces/{ws_id}/discovery/related",
                params={"node_id": source_id},
            )
            assert again.status_code == 200
            assert chosen["id"] not in [s["id"] for s in again.json()["suggestions"]]

            unknown = await client.post(
                f"/api/v1/workspaces/{ws_id}/discovery/related/accept",
                json={"nodeId": source_id, "suggestionId": "catalog:not-a-concept"},
            )
            assert unknown.status_code == 404

            missing_node = await client.get(
                f"/api/v1/workspaces/{ws_id}/discovery/related",
                params={"node_id": "node_missing"},
            )
            assert missing_node.status_code == 404

            other_ws = await _create_workspace(client, "Other discovery workspace")
            try:
                foreign = await client.post(
                    f"/api/v1/workspaces/{ws_id}/discovery/related/accept",
                    json={"nodeId": "node_from_other_workspace", "suggestionId": chosen["id"]},
                )
                assert foreign.status_code == 404
                assert other_ws
            finally:
                await client.delete(f"/api/v1/workspaces/{other_ws}")
        finally:
            await client.delete(f"/api/v1/workspaces/{ws_id}")


@pytest.mark.asyncio
async def test_related_concepts_honest_when_embeddings_unavailable() -> None:
    async with _client("usr_default_admin") as client:
        ws_id = await _create_workspace(client, "Smart discovery unavailable embeddings")
        try:
            node = await _create_node(
                client,
                ws_id,
                role="assistant",
                content="React hooks state management",
                highlightedContext="React Hooks",
            )
            app.dependency_overrides[get_discovery_service] = lambda: DiscoveryService(
                embedding_provider=FailingEmbeddingProvider()
            )
            related = await client.get(
                f"/api/v1/workspaces/{ws_id}/discovery/related",
                params={"node_id": node["id"]},
            )
            assert related.status_code == 200
            payload = related.json()
            assert payload["available"] is False
            assert payload["reason"] == "embedding_unavailable"
            assert payload["suggestions"] == []
        finally:
            await client.delete(f"/api/v1/workspaces/{ws_id}")


@pytest.mark.asyncio
async def test_discovery_endpoints_enforce_membership_and_write_roles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEFAULT_EMBEDDING_PROVIDER", "mock")
    async with _client("usr_default_admin") as owner:
        ws_id = await _create_workspace(owner, "Discovery auth fixture")
        try:
            node = await _create_node(
                owner,
                ws_id,
                role="assistant",
                content="React hooks and effects.",
                highlightedContext="React Hooks",
            )

            intruder_id = await _create_user("intruder")
            viewer_id = await _create_user("viewer")
            session_factory = get_session_factory()
            async with session_factory() as session:
                session.add(
                    WorkspaceMember(
                        id=f"wsm_{uuid.uuid4().hex[:12]}",
                        workspace_id=ws_id,
                        user_id=viewer_id,
                        role="viewer",
                    )
                )
                await session.commit()

            async with _client(intruder_id) as intruder:
                assert (
                    await intruder.get(
                        f"/api/v1/workspaces/{ws_id}/discovery/related",
                        params={"node_id": node["id"]},
                    )
                ).status_code == 404
                assert (
                    await intruder.get(
                        f"/api/v1/workspaces/{ws_id}/discovery/cross-workspace",
                        params={"node_id": node["id"]},
                    )
                ).status_code == 404
                assert (
                    await intruder.post(
                        f"/api/v1/workspaces/{ws_id}/discovery/related/accept",
                        json={"nodeId": node["id"], "suggestionId": "catalog:frontend:react_hooks"},
                    )
                ).status_code == 404
                assert (
                    await intruder.post(
                        f"/api/v1/workspaces/{ws_id}/discovery/enrich",
                        json={"nodeId": node["id"]},
                    )
                ).status_code == 404

            async with _client(viewer_id) as viewer:
                related = await viewer.get(
                    f"/api/v1/workspaces/{ws_id}/discovery/related",
                    params={"node_id": node["id"]},
                )
                assert related.status_code == 200
                assert (
                    await viewer.post(
                        f"/api/v1/workspaces/{ws_id}/discovery/related/accept",
                        json={"nodeId": node["id"], "suggestionId": "catalog:frontend:react_hooks"},
                    )
                ).status_code == 403
                assert (
                    await viewer.post(
                        f"/api/v1/workspaces/{ws_id}/discovery/enrich",
                        json={"nodeId": node["id"]},
                    )
                ).status_code == 403
        finally:
            await owner.delete(f"/api/v1/workspaces/{ws_id}")


@pytest.mark.asyncio
async def test_cross_workspace_linking_is_owner_scoped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEFAULT_EMBEDDING_PROVIDER", "mock")
    async with _client("usr_default_admin") as admin:
        ws_current = await _create_workspace(admin, "JavaScript workspace")
        ws_owned = await _create_workspace(admin, "Python workspace")
        intruder_ws: Optional[str] = None
        intruder_id = await _create_user("cross")
        try:
            current_node = await _create_node(
                admin,
                ws_current,
                role="assistant",
                content="Async/await in modern JavaScript.",
                highlightedContext="Async/Await",
            )
            owned_node = await _create_node(
                admin,
                ws_owned,
                role="user",
                content="Async/await in Python asyncio.",
                highlightedContext="Async/Await",
            )
            linked_concept = await admin.post(
                f"/api/v1/workspaces/{ws_owned}/concepts",
                json={
                    "name": "Async/Await",
                    "masteryLevel": "explored",
                    "nodeIds": [owned_node["id"]],
                },
            )
            assert linked_concept.status_code == 201

            # Another user owns a matching workspace; admin is only a shared member.
            async with _client(intruder_id) as intruder:
                intruder_ws = await _create_workspace(intruder, "Intruder workspace")
                await _create_node(
                    intruder,
                    intruder_ws,
                    role="user",
                    content="Async/await secret notes.",
                    highlightedContext="Async/Await",
                )
                session_factory = get_session_factory()
                async with session_factory() as session:
                    session.add(
                        WorkspaceMember(
                            id=f"wsm_{uuid.uuid4().hex[:12]}",
                            workspace_id=intruder_ws,
                            user_id="usr_default_admin",
                            role="editor",
                        )
                    )
                    await session.commit()

                intruder_view = await intruder.get(
                    f"/api/v1/workspaces/{intruder_ws}/discovery/cross-workspace",
                    params={"node_id": "node_unknown"},
                )
                assert intruder_view.status_code == 404

            matches = await admin.get(
                f"/api/v1/workspaces/{ws_current}/discovery/cross-workspace",
                params={"node_id": current_node["id"]},
            )
            assert matches.status_code == 200
            payload = matches.json()
            assert payload["workspaceId"] == ws_current
            assert len(payload["matches"]) >= 1
            owned_matches = [m for m in payload["matches"] if m["workspaceId"] == ws_owned]
            assert len(owned_matches) == 1
            match = owned_matches[0]
            assert match["workspaceName"] == "Python workspace"
            assert match["conceptName"] == "Async/Await"
            assert match["nodeId"] == owned_node["id"]
            assert match["chatId"] == owned_node["id"]
            assert all(m["workspaceId"] != ws_current for m in payload["matches"])
            assert all(m["workspaceId"] != intruder_ws for m in payload["matches"])

            # Intruder's own lookup must not see admin's workspaces.
            async with _client(intruder_id) as intruder:
                intruder_matches = await intruder.get(
                    f"/api/v1/workspaces/{intruder_ws}/discovery/cross-workspace",
                    params={"query": "Async/Await"},
                )
                assert intruder_matches.status_code == 200
                assert [
                    m
                    for m in intruder_matches.json()["matches"]
                    if m["workspaceId"] in {ws_current, ws_owned}
                ] == []

            no_match = await admin.get(
                f"/api/v1/workspaces/{ws_current}/discovery/cross-workspace",
                params={"query": "Unshared Topic That Appears Nowhere"},
            )
            assert no_match.status_code == 200
            assert no_match.json()["matches"] == []
        finally:
            if intruder_ws:
                async with _client(intruder_id) as intruder:
                    await intruder.delete(f"/api/v1/workspaces/{intruder_ws}")
            await admin.delete(f"/api/v1/workspaces/{ws_owned}")
            await admin.delete(f"/api/v1/workspaces/{ws_current}")


@pytest.mark.asyncio
async def test_cross_workspace_matching_uses_word_boundaries_and_bidirectional_phrases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEFAULT_EMBEDDING_PROVIDER", "mock")
    async with _client("usr_default_admin") as admin:
        ws_data = await _create_workspace(admin, "Data workspace")
        ws_metadata = await _create_workspace(admin, "Metadata workspace")
        ws_hooks = await _create_workspace(admin, "React hooks workspace")
        try:
            await _create_node(
                admin,
                ws_metadata,
                role="assistant",
                content="Data pipelines and catalog lineage.",
                highlightedContext="Data",
            )
            # Raw substring matching used to match "Data" inside "Metadata".
            data_response = await admin.get(
                f"/api/v1/workspaces/{ws_data}/discovery/cross-workspace",
                params={"query": "Metadata"},
            )
            assert data_response.status_code == 200
            assert [
                match
                for match in data_response.json()["matches"]
                if match["workspaceId"] == ws_metadata
            ] == []

            await _create_node(
                admin,
                ws_hooks,
                role="assistant",
                content="Hooks patterns compared across languages.",
                metadata={"title": "React Hooks in Python"},
            )
            # A shorter current term still matches a longer whole-phrase title.
            hooks_response = await admin.get(
                f"/api/v1/workspaces/{ws_data}/discovery/cross-workspace",
                params={"query": "React Hooks"},
            )
            assert hooks_response.status_code == 200
            assert any(
                match["workspaceId"] == ws_hooks
                and match["conceptName"] == "React Hooks in Python"
                for match in hooks_response.json()["matches"]
            )
        finally:
            await admin.delete(f"/api/v1/workspaces/{ws_hooks}")
            await admin.delete(f"/api/v1/workspaces/{ws_metadata}")
            await admin.delete(f"/api/v1/workspaces/{ws_data}")


@pytest.mark.asyncio
async def test_web_enrichment_creates_labeled_sub_branch_with_fake_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEFAULT_EMBEDDING_PROVIDER", "mock")
    fake_backend = FakeSearchBackend(
        results=[
            SearchResult(
                title="React Hooks reference",
                url="https://react.dev/reference/react/hooks",
                snippet="Official React documentation.\nCovers useState and useEffect.",
                provenance={"trust": "untrusted_evidence"},
            ),
            SearchResult(
                title="Practical hooks example",
                url="https://example.com/react-hooks-example",
                snippet="A real-world example of custom hooks.",
                provenance={"trust": "untrusted_evidence"},
            ),
        ]
    )
    app.dependency_overrides[get_discovery_service] = lambda: DiscoveryService(
        search_backend=fake_backend
    )
    async with _client("usr_default_admin") as client:
        ws_id = await _create_workspace(client, "Web enrichment fixture")
        try:
            source = await _create_node(
                client,
                ws_id,
                role="assistant",
                content="React hooks manage component state and effects.",
                highlightedContext="React Hooks",
            )
            enriched = await client.post(
                f"/api/v1/workspaces/{ws_id}/discovery/enrich",
                json={"nodeId": source["id"]},
            )
            assert enriched.status_code == 200, enriched.text
            payload = enriched.json()
            assert payload["workspaceId"] == ws_id
            assert payload["sourceNodeId"] == source["id"]
            assert payload["provider"] == "fake_search"
            assert payload["searchedAt"]
            assert len(payload["sources"]) == 2
            assert payload["sources"][0]["url"] == "https://react.dev/reference/react/hooks"
            node = payload["node"]
            assert node["role"] == "assistant"
            assert node["parentId"] == source["id"]
            assert node["content"].startswith("[Web Source]")
            assert "React Hooks reference" in node["content"]
            assert "https://react.dev/reference/react/hooks" in node["content"]
            assert "Official React documentation. Covers useState and useEffect." in node["content"]
            assert "Practical hooks example" in node["content"]
            metadata = node["metadata"]
            assert metadata["origin"] == "web_enrichment"
            assert metadata["untrustedEvidence"] is True
            assert metadata["trust"] == "untrusted_evidence"
            assert metadata["sourceNodeId"] == source["id"]
            assert len(metadata["webSources"]) == 2
            assert fake_backend.queries and "React Hooks" in fake_backend.queries[0]

            snapshot = await client.get(
                f"/api/v1/workspaces/{ws_id}/graph", params={"root_id": source["id"]}
            )
            assert snapshot.status_code == 200
            node_ids = [n["id"] for n in snapshot.json()["nodes"]]
            assert source["id"] in node_ids
            assert node["id"] in node_ids
        finally:
            await client.delete(f"/api/v1/workspaces/{ws_id}")


@pytest.mark.asyncio
async def test_web_enrichment_is_honest_on_unavailable_error_and_empty_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEFAULT_EMBEDDING_PROVIDER", "mock")
    async with _client("usr_default_admin") as client:
        ws_id = await _create_workspace(client, "Web enrichment honest states")
        try:
            source = await _create_node(
                client,
                ws_id,
                role="assistant",
                content="React hooks manage state.",
                highlightedContext="React Hooks",
            )

            # Default test configuration has no live search credentials configured.
            unavailable = await client.post(
                f"/api/v1/workspaces/{ws_id}/discovery/enrich",
                json={"nodeId": source["id"]},
            )
            assert unavailable.status_code == 503
            error = unavailable.json()["error"]
            assert error["code"] == "SEARCH_NOT_CONFIGURED"
            assert error["nextAction"] == "configure_search"

            failing_backend = FakeSearchBackend(
                error=SearchError(
                    "SEARCH_UNAVAILABLE",
                    "Search is temporarily unavailable. Retry to continue.",
                )
            )
            app.dependency_overrides[get_discovery_service] = lambda: DiscoveryService(
                search_backend=failing_backend
            )
            failed = await client.post(
                f"/api/v1/workspaces/{ws_id}/discovery/enrich",
                json={"nodeId": source["id"]},
            )
            assert failed.status_code == 503
            failed_error = failed.json()["error"]
            assert failed_error["code"] == "SEARCH_UNAVAILABLE"
            assert failed_error["recoverable"] is True
            assert failed_error["nextAction"] == "retry"
            assert failing_backend.queries

            empty_backend = FakeSearchBackend(results=[])
            app.dependency_overrides[get_discovery_service] = lambda: DiscoveryService(
                search_backend=empty_backend
            )
            ungrounced = await client.post(
                f"/api/v1/workspaces/{ws_id}/discovery/enrich",
                json={"nodeId": source["id"]},
            )
            assert ungrounced.status_code == 503
            assert ungrounced.json()["error"]["code"] == "SEARCH_UNGROUNDED"

            snapshot = await client.get(
                f"/api/v1/workspaces/{ws_id}/graph", params={"root_id": source["id"]}
            )
            assert snapshot.status_code == 200
            nodes = snapshot.json()["nodes"]
            assert [n["id"] for n in nodes] == [source["id"]]

            missing = await client.post(
                f"/api/v1/workspaces/{ws_id}/discovery/enrich",
                json={"nodeId": "node_does_not_exist"},
            )
            assert missing.status_code == 404
        finally:
            await client.delete(f"/api/v1/workspaces/{ws_id}")
