"""BD-120 — Import ecosystem backend coverage.

Every source (YouTube URL, article URL, GitHub README URL, uploaded PDF and
Markdown documents) is exercised through the real API and persistence layer
with deterministic fetcher/provider fixtures: no live network or provider calls.
"""

import io
import uuid
from types import SimpleNamespace
from typing import List, Optional

import pytest
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.user import WorkspaceMember
from models.workspace import NodeModel
from pypdf import PdfReader
from routers.imports import get_import_service
from services.import_service import (
    FetchedSource,
    ImportService,
    ProviderConceptExtractor,
)
from services.roadmap.source_fetcher import SourceFetchError
from sqlalchemy import select


class FixtureFetcher:
    def __init__(
        self,
        result: Optional[FetchedSource] = None,
        error: Optional[Exception] = None,
    ) -> None:
        self.result = result
        self.error = error
        self.calls: List[str] = []

    async def fetch_url(self, url: str) -> FetchedSource:
        self.calls.append(url)
        if self.error is not None:
            raise self.error
        assert self.result is not None
        return self.result


class FakeProvider:
    def __init__(self, content: str) -> None:
        self.content = content
        self.calls: List[object] = []

    async def generate(self, messages, config=None):  # noqa: ANN001
        self.calls.append((messages, config))
        return SimpleNamespace(content=self.content)


@pytest.fixture(autouse=True)
def _clear_import_override():
    yield
    app.dependency_overrides.pop(get_import_service, None)


def _install_service(fetcher: FixtureFetcher, provider: object = None) -> None:
    extractor = ProviderConceptExtractor(provider=provider)
    app.dependency_overrides[get_import_service] = lambda: ImportService(
        fetcher=fetcher, extractor=extractor
    )


async def _register(client: AsyncClient, prefix: str) -> str:
    email = f"import_{prefix}_{uuid.uuid4().hex[:8]}@example.com"
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "PasswordStrong123!"},
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["user"]["id"]


async def _create_workspace(client: AsyncClient, name: str = "Import Lab") -> str:
    resp = await client.post("/api/v1/workspaces", json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _pdf_bytes(text: str) -> bytes:
    writer = __import__("pypdf").PdfWriter()
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    content = DecodedStreamObject()
    content.set_data(f"BT /F1 12 Tf 20 700 Td ({text}) Tj ET".encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(content)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _error(response) -> dict:
    body = response.json()
    return body.get("error", body)


@pytest.mark.asyncio
async def test_youtube_url_import_creates_persisted_graph_with_provenance() -> None:
    fetcher = FixtureFetcher(
        FetchedSource(
            kind="youtube",
            title="Async Python Deep Dive",
            text=(
                "# Async Python Deep Dive\n\n"
                "## Event Loops\n\nAn event loop schedules coroutines on a single thread. "
                "Event loops poll ready callbacks and timers.\n\n"
                "## Coroutines\n\nCoroutines yield control at await points. "
                "Await bridges coroutines with the event loop.\n"
            ),
            canonical_url="https://www.youtube.com/watch?v=abc123XYZ",
            extraction_method="youtube_captions",
        )
    )
    _install_service(fetcher)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "yt")
        ws_id = await _create_workspace(client, "YouTube Import")

        resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/import",
            json={"sourceUrl": "https://www.youtube.com/watch?v=abc123XYZ"},
        )
        assert resp.status_code == 201, resp.text
        result = resp.json()

        assert result["kind"] == "youtube"
        assert result["extractionMethod"] == "youtube_captions"
        assert result["createdConcepts"] >= 2
        assert result["createdNodes"] == 1 + result["createdConcepts"]
        assert result["createdEdges"] == result["createdConcepts"]
        assert result["chunkCount"] >= 1
        provenance = result["provenance"]
        assert provenance["kind"] == "youtube"
        assert provenance["source_url"] == "https://www.youtube.com/watch?v=abc123XYZ"
        assert provenance["title"] == "Async Python Deep Dive"
        assert provenance["extraction_method"] == "youtube_captions"
        assert provenance["chunk_count"] == result["chunkCount"]
        assert "storage_path" not in str(provenance)
        assert fetcher.calls == ["https://www.youtube.com/watch?v=abc123XYZ"]

        snapshot = (await client.get(f"/api/v1/workspaces/{ws_id}/graph")).json()
        root = next(n for n in snapshot["nodes"] if n["id"] == result["rootNodeId"])
        assert root["role"] == "assistant"
        assert root["metadata"]["import_provenance"]["kind"] == "youtube"
        assert root["metadata"]["import_provenance"]["source_url"] == (
            "https://www.youtube.com/watch?v=abc123XYZ"
        )
        assert root["metadata"]["import_provenance"]["chunk_count"] >= 1
        assert len(snapshot["nodes"]) == result["createdNodes"]
        assert len(snapshot["edges"]) == result["createdEdges"]
        assert all(edge["relationType"] == "import" for edge in snapshot["edges"])
        child_provenance = [
            n["metadata"].get("import_provenance")
            for n in snapshot["nodes"]
            if n["id"] != result["rootNodeId"]
        ]
        assert all(p and p["kind"] == "youtube" for p in child_provenance)

        concepts = (await client.get(f"/api/v1/workspaces/{ws_id}/concepts")).json()
        assert len(concepts) == result["createdConcepts"]
        names = {concept["name"] for concept in concepts}
        assert "Event Loops" in names
        assert any(
            concept["metadata"].get("import_provenance", {}).get("source_url")
            == "https://www.youtube.com/watch?v=abc123XYZ"
            for concept in concepts
        )


@pytest.mark.asyncio
async def test_article_url_import_uses_fixture_text() -> None:
    fetcher = FixtureFetcher(
        FetchedSource(
            kind="article",
            title="Raft Consensus Explained",
            text=(
                "# Raft Consensus Explained\n\n"
                "## Leader Election\n\nRandomized election timeouts avoid split votes.\n\n"
                "## Log Replication\n\nFollowers append replicated entries in order.\n"
            ),
            canonical_url="https://example.com/raft-consensus",
            extraction_method="html_text",
        )
    )
    _install_service(fetcher)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "article")
        ws_id = await _create_workspace(client, "Article Import")

        resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/import",
            json={"sourceUrl": "https://example.com/raft-consensus"},
        )
        assert resp.status_code == 201, resp.text
        result = resp.json()
        assert result["kind"] == "article"
        assert result["provenance"]["source_url"] == "https://example.com/raft-consensus"
        assert result["provenance"]["extraction_method"] == "html_text"
        assert result["createdConcepts"] >= 2
        assert fetcher.calls == ["https://example.com/raft-consensus"]
        concepts = (await client.get(f"/api/v1/workspaces/{ws_id}/concepts")).json()
        assert {"Leader Election", "Log Replication"} <= {c["name"] for c in concepts}


@pytest.mark.asyncio
async def test_github_readme_url_import_creates_draft() -> None:
    fetcher = FixtureFetcher(
        FetchedSource(
            kind="github_readme",
            title="graphmind/README.md",
            text=(
                "# GraphMind\n\n"
                "## Architecture\n\nFastAPI backend and Next.js frontend.\n\n"
                "## Persistence\n\nPostgreSQL with pgvector stores graph nodes.\n"
            ),
            canonical_url="https://github.com/example/graphmind",
            extraction_method="github_readme",
        )
    )
    _install_service(fetcher)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "github")
        ws_id = await _create_workspace(client, "GitHub Import")

        resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/import",
            json={"sourceUrl": "https://github.com/example/graphmind"},
        )
        assert resp.status_code == 201, resp.text
        result = resp.json()
        assert result["kind"] == "github_readme"
        assert result["provenance"]["filename"] is None
        assert result["createdConcepts"] >= 2
        snapshot = (await client.get(f"/api/v1/workspaces/{ws_id}/graph")).json()
        assert any(
            n["metadata"].get("import_provenance", {}).get("kind") == "github_readme"
            for n in snapshot["nodes"]
        )


@pytest.mark.asyncio
async def test_pdf_upload_import_extracts_text_and_persists_document_provenance() -> None:
    # Uploads do not need the network fetcher; install a failing one to prove it.
    _install_service(FixtureFetcher(error=AssertionError("network must not be used")))

    pdf = _pdf_bytes("Distributed Consensus covers Raft leader election and log replication.")
    assert PdfReader(io.BytesIO(pdf)).pages

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "pdf")
        ws_id = await _create_workspace(client, "PDF Import")

        resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/import",
            files={"file": ("raft_notes.pdf", io.BytesIO(pdf), "application/pdf")},
        )
        assert resp.status_code == 201, resp.text
        result = resp.json()
        assert result["kind"] == "document"
        assert result["extractionMethod"] == "document_pdf"
        assert result["provenance"]["filename"] == "raft_notes.pdf"
        assert result["provenance"]["source_url"] is None
        assert "storage_path" not in str(result)
        assert result["chunkCount"] >= 1
        assert result["createdConcepts"] >= 1
        snapshot = (await client.get(f"/api/v1/workspaces/{ws_id}/graph")).json()
        assert len(snapshot["nodes"]) == result["createdNodes"]
        assert any(
            "Raft" in n["metadata"].get("import_provenance", {}).get("title", "")
            or "raft_notes" in n["metadata"].get("import_provenance", {}).get("title", "")
            for n in snapshot["nodes"]
        )


@pytest.mark.asyncio
async def test_markdown_upload_import_and_provider_extraction_fixture() -> None:
    provider = FakeProvider(
        '[{"name": "Raft Consensus", "description": "Consensus via leader election."},'
        '{"name": "Commit Index", "description": "Highest replicated log entry."}]'
    )
    _install_service(FixtureFetcher(error=AssertionError("network must not be used")), provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "markdown")
        ws_id = await _create_workspace(client, "Markdown Import")
        resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/import",
            files={
                "file": (
                    "consensus.md",
                    io.BytesIO(b"# Consensus\n\n## Raft\n\nLeader election and log replication."),
                    "text/markdown",
                )
            },
        )
        assert resp.status_code == 201, resp.text
        result = resp.json()
        assert result["kind"] == "document"
        assert result["provenance"]["filename"] == "consensus.md"
        assert result["createdConcepts"] == 2
        assert provider.calls
        concepts = (await client.get(f"/api/v1/workspaces/{ws_id}/concepts")).json()
        assert {c["name"] for c in concepts} == {"Raft Consensus", "Commit Index"}


@pytest.mark.asyncio
async def test_import_errors_are_structured_and_retryable() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "errors")
        ws_id = await _create_workspace(client, "Import Errors")

        # Localhost / non-public URL is blocked before any fetch.
        _install_service(FixtureFetcher(error=AssertionError("must not fetch")))
        blocked = await client.post(
            f"/api/v1/workspaces/{ws_id}/import",
            json={"sourceUrl": "http://localhost:8080/secret"},
        )
        assert blocked.status_code == 400
        err = _error(blocked)
        assert err["code"] == "URL_BLOCKED"
        assert err["recoverable"] is False

        # Missing/invalid body.
        missing = await client.post(f"/api/v1/workspaces/{ws_id}/import", json={})
        assert missing.status_code == 400
        assert _error(missing)["code"] == "VALIDATION_ERROR"

        # Unreachable source is honest and retryable.
        _install_service(
            FixtureFetcher(error=SourceFetchError("SOURCE_UNAVAILABLE", "This source could not be reached"))
        )
        unavailable = await client.post(
            f"/api/v1/workspaces/{ws_id}/import",
            json={"sourceUrl": "https://example.com/down"},
        )
        assert unavailable.status_code == 502
        err = _error(unavailable)
        assert err["code"] == "SOURCE_UNAVAILABLE"
        assert err["recoverable"] is True
        assert err["nextAction"] == "retry"

        # Missing YouTube captions are explicit and retryable.
        _install_service(
            FixtureFetcher(
                error=SourceFetchError(
                    "TRANSCRIPT_UNAVAILABLE", "This YouTube video has no public captions available to import"
                )
            )
        )
        no_captions = await client.post(
            f"/api/v1/workspaces/{ws_id}/import",
            json={"sourceUrl": "https://www.youtube.com/watch?v=nocaptions1"},
        )
        assert no_captions.status_code == 502
        err = _error(no_captions)
        assert err["code"] == "TRANSCRIPT_UNAVAILABLE"
        assert err["recoverable"] is True

        # Unsupported source type.
        _install_service(
            FixtureFetcher(error=SourceFetchError("UNSUPPORTED_SOURCE", "Use an HTML, text or text PDF source"))
        )
        unsupported = await client.post(
            f"/api/v1/workspaces/{ws_id}/import",
            json={"sourceUrl": "https://example.com/video.mp4"},
        )
        assert unsupported.status_code == 422
        assert _error(unsupported)["code"] == "UNSUPPORTED_SOURCE"

        # Unsupported upload extension and empty upload.
        _install_service(FixtureFetcher())
        bad_ext = await client.post(
            f"/api/v1/workspaces/{ws_id}/import",
            files={"file": ("payload.exe", io.BytesIO(b"MZ"), "application/octet-stream")},
        )
        assert bad_ext.status_code == 422
        assert _error(bad_ext)["code"] == "UNSUPPORTED_SOURCE"

        empty = await client.post(
            f"/api/v1/workspaces/{ws_id}/import",
            files={"file": ("notes.txt", io.BytesIO(b""), "text/plain")},
        )
        assert empty.status_code == 400
        assert _error(empty)["code"] == "VALIDATION_ERROR"

        unreadable_pdf = await client.post(
            f"/api/v1/workspaces/{ws_id}/import",
            files={"file": ("broken.pdf", io.BytesIO(b"%PDF-not-really"), "application/pdf")},
        )
        assert unreadable_pdf.status_code == 422
        assert _error(unreadable_pdf)["code"] == "UNSUPPORTED_SOURCE"

        # Failed imports must not persist partial nodes.
        async with get_session_factory()() as db:
            nodes = (
                await db.execute(select(NodeModel).where(NodeModel.workspace_id == ws_id))
            ).scalars().all()
            assert nodes == []


@pytest.mark.asyncio
async def test_import_enforces_file_size_validation(monkeypatch) -> None:
    import services.import_service as import_service_module

    monkeypatch.setattr(import_service_module, "MAX_FILE_SIZE_BYTES", 8)
    _install_service(FixtureFetcher())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "size")
        ws_id = await _create_workspace(client, "Size Limit")
        resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/import",
            files={"file": ("notes.txt", io.BytesIO(b"too many bytes"), "text/plain")},
        )
        assert resp.status_code == 400
        assert _error(resp)["code"] == "VALIDATION_ERROR"


@pytest.mark.asyncio
async def test_import_requires_workspace_write_and_isolates_other_tenants() -> None:
    _install_service(
        FixtureFetcher(
            FetchedSource(
                kind="article",
                title="Private Source",
                text="# Private Source\n\n## Notes\n\nShould only reach the owner workspace.",
                canonical_url="https://example.com/private",
                extraction_method="html_text",
            )
        )
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as owner:
        await _register(owner, "owner")
        ws_id = await _create_workspace(owner, "Owner Import Lab")

        async with AsyncClient(transport=transport, base_url="http://test") as viewer:
            viewer_id = await _register(viewer, "viewer")
            async with get_session_factory()() as db:
                db.add(WorkspaceMember(workspace_id=ws_id, user_id=viewer_id, role="viewer"))
                await db.commit()
            viewer_resp = await viewer.post(
                f"/api/v1/workspaces/{ws_id}/import",
                json={"sourceUrl": "https://example.com/private"},
            )
            assert viewer_resp.status_code == 403

        async with AsyncClient(transport=transport, base_url="http://test") as intruder:
            await _register(intruder, "intruder")
            intruder_resp = await intruder.post(
                f"/api/v1/workspaces/{ws_id}/import",
                json={"sourceUrl": "https://example.com/private"},
            )
            assert intruder_resp.status_code == 404
            upload_resp = await intruder.post(
                f"/api/v1/workspaces/{ws_id}/import",
                files={"file": ("notes.txt", io.BytesIO(b"secret"), "text/plain")},
            )
            assert upload_resp.status_code == 404
