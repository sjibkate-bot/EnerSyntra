"""Database access with per-request tenant scoping.

Every request runs in one transaction that starts with
``SET LOCAL app.tenant_id``; PostgreSQL row-level security then hides every
other tenant's rows, even if a query forgets a WHERE clause.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator
from uuid import UUID

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from .config import settings

_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


def engine() -> Engine:
    global _engine, _factory
    if _engine is None:
        _engine = create_engine(settings.database_url, pool_pre_ping=True, future=True)
        _factory = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def configure(url: str) -> None:
    """Point the app at another database (used by tests)."""
    global _engine, _factory
    if _engine is not None:
        _engine.dispose()
    _engine = create_engine(url, pool_pre_ping=True, future=True)
    _factory = sessionmaker(_engine, expire_on_commit=False)


@contextmanager
def session() -> Iterator[Session]:
    """An unscoped session: only the auth lookup function is visible without a tenant."""
    engine()
    assert _factory is not None
    with _factory() as s, s.begin():
        yield s


@contextmanager
def tenant_session(tenant_id: UUID) -> Iterator[Session]:
    """A transaction scoped to one tenant. Commits on success, rolls back on error."""
    engine()
    assert _factory is not None
    with _factory() as s, s.begin():
        s.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})
        yield s
