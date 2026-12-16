"""Unit tests for read-replica URL selection, routing, and health reporting.

These tests never connect to a replica: engine objects are created lazily and
point at unreachable/mock hosts, and session behavior uses fakes.
"""

from typing import Any, Iterator

import database
import pytest
from config import get_settings
from database import get_db, get_read_db
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient
from main import app
from sqlalchemy.pool import NullPool


@pytest.fixture(autouse=True)
def reset_database_config() -> Any:
    """Ensure cached engines do not leak between tests."""
    database.reset_database_state()
    yield
    database.reset_database_state()


class FakeReadSession:
    def __init__(self) -> None:
        self.commit_calls = 0
        self.rollback_calls = 0
        self.closed = False

    async def __aenter__(self) -> "FakeReadSession":
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> bool:
        self.closed = True
        return False

    async def commit(self) -> None:
        self.commit_calls += 1

    async def rollback(self) -> None:
        self.rollback_calls += 1


def _iter_api_routes() -> Iterator[tuple[str, APIRoute]]:
    for route in app.routes:
        if isinstance(route, APIRoute):
            yield route.path, route
            continue
        original = getattr(route, "original_router", None)
        if original is None:
            continue
        context = getattr(route, "include_context", None)
        prefix = getattr(context, "prefix", "") or ""
        for nested in original.routes:
            if isinstance(nested, APIRoute):
                yield f"{prefix}{nested.path}", nested


def _endpoint_db_dependency(path: str, method: str) -> str:
    for route_path, route in _iter_api_routes():
        if route_path != path or route.methods is None or method not in route.methods:
            continue
        for dependency in route.dependant.dependencies:
            call = dependency.call
            if call is get_db:
                return "primary"
            if call is get_read_db:
                return "read"
    raise AssertionError(f"No db dependency found for {method} {path}")


def test_replica_unset_falls_back_to_primary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "REPLICA_DATABASE_URL", None)

    assert database.get_replica_db_url() is None
    assert database.is_replica_active() is False
    assert database.get_replica_target() == "primary"
    assert database.get_replica_status() == {
        "configured": False,
        "active": False,
        "target": "primary",
        "host": None,
    }


def test_blank_replica_url_falls_back_to_primary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "REPLICA_DATABASE_URL", "   ")

    assert database.get_replica_db_url() is None
    assert database.is_replica_active() is False
    assert database.get_replica_status()["configured"] is False


def test_plain_postgresql_replica_url_is_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        get_settings(),
        "REPLICA_DATABASE_URL",
        "postgresql://replica_user:replica_secret@replica.internal:5432/graphmind_replica",
    )

    assert (
        database.get_replica_db_url()
        == "postgresql+asyncpg://replica_user:replica_secret@replica.internal:5432/graphmind_replica"
    )
    assert database.is_replica_active() is True
    assert database.get_replica_target() == "replica"
    status = database.get_replica_status()
    assert status == {
        "configured": True,
        "active": True,
        "target": "replica",
        "host": "replica.internal",
    }
    assert "replica_secret" not in str(status)
    assert "replica_user" not in str(status)


def test_replica_equal_to_primary_falls_back_to_primary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary_url = database.get_db_url()
    replica_url = primary_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    monkeypatch.setattr(get_settings(), "REPLICA_DATABASE_URL", replica_url)

    assert database.is_replica_active() is False
    assert database.get_replica_target() == "primary"
    status = database.get_replica_status()
    assert status["configured"] is True
    assert status["active"] is False
    assert status["target"] == "primary"


def test_replica_engine_and_factory_binding(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        get_settings(),
        "REPLICA_DATABASE_URL",
        "postgresql://replica:secret@replica.internal:5432/graphmind_replica",
    )

    primary_engine = database.get_engine()
    replica_engine = database.get_replica_engine()

    assert replica_engine is not primary_engine
    assert replica_engine.url.host == "replica.internal"
    assert primary_engine.url.host != "replica.internal"
    assert isinstance(replica_engine.pool, NullPool)

    read_factory = database.get_read_session_factory()
    primary_factory = database.get_session_factory()
    assert read_factory is not primary_factory
    assert read_factory.kw["bind"] is replica_engine
    assert primary_factory.kw["bind"] is primary_engine
    assert database.get_replica_engine() is replica_engine


def test_unset_replica_reuses_primary_engine_and_factory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "REPLICA_DATABASE_URL", None)

    assert database.get_replica_engine() is database.get_engine()
    assert database.get_read_session_factory() is database.get_session_factory()


def test_duplicate_replica_url_reuses_primary_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "REPLICA_DATABASE_URL", database.get_db_url())

    assert database.get_replica_engine() is database.get_engine()
    assert database.get_read_session_factory() is database.get_session_factory()


async def test_get_read_db_rolls_back_without_committing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeReadSession()
    monkeypatch.setattr(database, "get_read_session_factory", lambda: lambda: session)

    generator = database.get_read_db()
    yielded = await anext(generator)
    assert yielded is session
    await generator.aclose()

    assert session.commit_calls == 0
    assert session.rollback_calls == 1
    assert session.closed is True


async def test_get_read_db_rolls_back_and_propagates_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeReadSession()
    monkeypatch.setattr(database, "get_read_session_factory", lambda: lambda: session)

    generator = database.get_read_db()
    assert await anext(generator) is session
    with pytest.raises(RuntimeError, match="boom"):
        await generator.athrow(RuntimeError("boom"))

    assert session.commit_calls == 0
    assert session.rollback_calls == 1
    assert session.closed is True


@pytest.mark.parametrize(
    ("path", "method"),
    [
        ("/api/v1/workspaces/{workspace_id}/search/semantic", "POST"),
        ("/api/v1/workspaces/{workspace_id}/search", "POST"),
        ("/api/v1/workspaces/{workspace_id}/discover/links", "GET"),
    ],
)
def test_read_only_search_endpoints_use_read_db(path: str, method: str) -> None:
    assert _endpoint_db_dependency(path, method) == "read"


@pytest.mark.parametrize(
    ("path", "method"),
    [
        ("/api/v1/workspaces", "GET"),
        ("/api/v1/workspaces", "POST"),
        ("/api/v1/workspaces/{workspace_id}", "GET"),
        ("/api/v1/workspaces/{workspace_id}", "DELETE"),
        ("/api/v1/workspaces/{workspace_id}/nodes", "POST"),
        ("/api/v1/workspaces/{workspace_id}/delta", "POST"),
    ],
)
def test_primary_endpoints_stay_on_primary_db(path: str, method: str) -> None:
    assert _endpoint_db_dependency(path, method) == "primary"


async def test_health_reports_primary_when_replica_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "REPLICA_DATABASE_URL", None)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["read_replica"] == {
        "configured": False,
        "active": False,
        "target": "primary",
        "host": None,
    }


async def test_health_reports_active_replica_without_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        get_settings(),
        "REPLICA_DATABASE_URL",
        "postgresql://replica_user:replica_secret@replica.internal:5432/graphmind_replica",
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert "replica_secret" not in response.text
    assert "replica_user" not in response.text
    assert response.json()["read_replica"] == {
        "configured": True,
        "active": True,
        "target": "replica",
        "host": "replica.internal",
    }
