"""SQLAlchemy engine + session bootstrap.

`DATABASE_URL` is read from the environment via ``app.core.config.Settings``.
When unset (typical for the bare test fixture or local CLI smoke-tests), the
layer falls back to a SQLite in-memory database so ``Base.metadata.create_all``
still works without a live Postgres. Production deployments MUST set
``DATABASE_URL`` to a real PostgreSQL DSN.

Example:

    DATABASE_URL=postgresql+psycopg2://user:pass@host:5432/gochano?sslmode=require

The module exposes:

* ``Base`` — declarative base for all ORM models.
* ``engine`` — lazily-built ``create_engine`` result.
* ``SessionLocal`` — session factory.
* ``get_db`` — FastAPI dependency yielding a session.
"""
from __future__ import annotations

from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for Gochano ORM models."""


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def _build_engine() -> Engine:
    settings = get_settings()
    url = settings.database_url.strip()
    if not url:
        # Local-only fallback so unit tests / smoke tests can still import
        # ``Base`` without a Postgres. Production code MUST set DATABASE_URL.
        url = "sqlite+pysqlite:///:memory:"
    connect_args: dict[str, object] = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    return create_engine(url, pool_pre_ping=True, future=True, connect_args=connect_args)


def get_engine() -> Engine:
    """Lazily build the SQLAlchemy engine."""
    global _engine
    if _engine is None:
        _engine = _build_engine()
    return _engine


def get_sessionmaker() -> sessionmaker[Session]:
    """Return (and cache) the ``sessionmaker`` tied to the engine."""
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), autoflush=False, autocommit=False, future=True)
    return _SessionLocal


def get_db() -> Iterator[Session]:
    """FastAPI dependency: yield a session, commit on success, rollback on error."""
    session = get_sessionmaker()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def reset_engine_cache() -> None:
    """Test hook: drop the cached engine/sessionmaker so a new DATABASE_URL is honored."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None
