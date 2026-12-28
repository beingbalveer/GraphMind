import sys
from typing import AsyncGenerator, Optional, TypedDict

import structlog
from config import get_settings
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

logger = structlog.get_logger()


class Base(DeclarativeBase):
    """
    Base declarative class for all SQLAlchemy ORM models in GraphMind.
    """

    pass


class ReplicaStatus(TypedDict):
    configured: bool
    active: bool
    target: str
    host: Optional[str]


_engine: Optional[AsyncEngine] = None
_session_factory: Optional[async_sessionmaker[AsyncSession]] = None
_replica_engine: Optional[AsyncEngine] = None
_read_session_factory: Optional[async_sessionmaker[AsyncSession]] = None


def _normalize_db_url(raw_url: str) -> str:
    if raw_url.startswith("postgresql://"):
        return raw_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return raw_url


def get_db_url() -> str:
    """
    Resolve and normalize the PostgreSQL connection string for asyncpg.
    """
    raw_url = get_settings().DATABASE_URL or (
        "postgresql+asyncpg://balveerd:1234@localhost:5432/graphmind"
    )
    return _normalize_db_url(raw_url)


def get_replica_db_url() -> Optional[str]:
    """
    Resolve and normalize the optional read-replica connection string.

    Returns None when REPLICA_DATABASE_URL is unset or blank.
    """
    raw_url = (get_settings().REPLICA_DATABASE_URL or "").strip()
    if not raw_url:
        return None
    return _normalize_db_url(raw_url)


def is_replica_active() -> bool:
    """
    Whether read traffic should use a distinct configured replica.

    A blank replica URL or one that resolves to the primary database falls back
    to the primary engine so no duplicate pool is created.
    """
    replica_url = get_replica_db_url()
    return replica_url is not None and replica_url != get_db_url()


def get_replica_target() -> str:
    """Return the active read target: ``replica`` or ``primary``."""
    return "replica" if is_replica_active() else "primary"


def get_replica_status() -> ReplicaStatus:
    """Expose a safe, credential-free summary of read-replica configuration."""
    replica_url = get_replica_db_url()
    host: Optional[str] = None
    if replica_url:
        try:
            host = make_url(replica_url).host
        except ArgumentError:
            host = None
    active = is_replica_active()
    return {
        "configured": replica_url is not None,
        "active": active,
        "target": "replica" if active else "primary",
        "host": host,
    }


def _build_engine(db_url: str, role: str) -> AsyncEngine:
    runtime_settings = get_settings()
    is_test = "pytest" in sys.modules or runtime_settings.ENVIRONMENT == "test"
    if is_test:
        return create_async_engine(
            db_url,
            echo=False,
            poolclass=NullPool,
        )
    logger.info(
        "Initializing SQLAlchemy async database engine",
        role=role,
        url=db_url.split("@")[-1],
    )
    return create_async_engine(
        db_url,
        echo=False,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
    )


def get_engine() -> AsyncEngine:
    """
    Get or create the singleton async SQLAlchemy engine for primary writes.
    """
    global _engine
    if _engine is None:
        _engine = _build_engine(get_db_url(), "primary")
    return _engine


def get_replica_engine() -> AsyncEngine:
    """
    Get the read-replica engine, or the primary engine when no replica is active.
    """
    global _replica_engine
    if not is_replica_active():
        return get_engine()
    if _replica_engine is None:
        replica_url = get_replica_db_url()
        assert replica_url is not None
        _replica_engine = _build_engine(replica_url, "replica")
    return _replica_engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """
    Get or create the singleton async session factory for primary writes.
    """
    global _session_factory
    if _session_factory is None:
        engine = get_engine()
        _session_factory = async_sessionmaker(
            bind=engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


def get_read_session_factory() -> async_sessionmaker[AsyncSession]:
    """
    Get the session factory for read-only traffic.

    Falls back to the primary session factory when no distinct replica is
    configured.
    """
    global _read_session_factory
    if not is_replica_active():
        return get_session_factory()
    if _read_session_factory is None:
        _read_session_factory = async_sessionmaker(
            bind=get_replica_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _read_session_factory


def reset_database_state() -> None:
    """
    Clear cached engines and session factories.

    Intended for tests that exercise configuration changes between cases.
    """
    global _engine, _session_factory, _replica_engine, _read_session_factory
    _engine = None
    _session_factory = None
    _replica_engine = None
    _read_session_factory = None


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency yielding an async database session per request.
    """
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception as e:
            await session.rollback()
            logger.error("Database transaction rolled back due to error", error=str(e))
            raise
        finally:
            await session.close()


async def get_read_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency yielding a read-only session on the replica (or primary).

    Never commits: any changes are rolled back and the session is closed when
    the request finishes.
    """
    factory = get_read_session_factory()
    async with factory() as session:
        try:
            yield session
        except Exception as e:
            logger.error("Read database transaction rolled back due to error", error=str(e))
            raise
        finally:
            await session.rollback()
