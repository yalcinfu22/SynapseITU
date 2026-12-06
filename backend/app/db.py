"""The PostgreSQL connection of the backend (ADR-0003).

``DATABASE_URL`` is the same variable that Compose gives the backend (WBS-14.6) and that the
migrations read (``backend/migrations/env.py``). Without it, the app has no storage and the
modules that need it answer 503 ``not_configured`` (Design Spec, Section 2, R3).
"""

from sqlalchemy import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.ext.asyncio import AsyncSession as AsyncSession  # re-export for modules


def async_database_url(value: str) -> str:
    """``postgresql://...`` as Compose writes it, with the asyncpg driver of the app."""
    url = make_url(value)
    if url.get_backend_name() != "postgresql":
        raise ValueError("DATABASE_URL must point to PostgreSQL")
    return url.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False)


def create_engine(database_url: str) -> AsyncEngine:
    # pool_pre_ping: a connection dropped by a database restart is replaced, not reused.
    return create_async_engine(
        async_database_url(database_url), pool_pre_ping=True, hide_parameters=True
    )


def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False: records read in a transaction stay usable after it ends.
    return async_sessionmaker(engine, expire_on_commit=False)
