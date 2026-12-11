"""The PostgreSQL connection of the backend (ADR-0003).

``DATABASE_URL`` is the same variable that Compose gives the backend (WBS-14.6) and that the
migrations read (``backend/migrations/env.py``). Without it, the app has no storage and the
modules that need it answer 503 ``not_configured`` (Design Spec, Section 2, R3).
"""

from asyncio import Task, current_task
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar

from sqlalchemy import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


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


class Database:
    """One transaction that every module's repository shares (ADR-0003).

    A service method opens ``transaction()``; each repository then reads and writes through
    ``session()``. A transaction opened inside another one joins it, so a change in one module
    and the changes it causes in another (publishing an opportunity and creating its board,
    WBS-14.7) are saved together or not at all.
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._sessions = session_factory(engine)
        self._current: ContextVar[tuple[Task, AsyncSession] | None] = ContextVar(
            f"database_session_{id(self)}", default=None
        )

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        if self._current.get() is not None:  # join only in the owning task
            self.session()
            yield
            return
        owner = current_task()
        if owner is None:
            raise RuntimeError("database transaction requires an asyncio task")
        async with self._sessions() as session, session.begin():
            token = self._current.set((owner, session))
            try:
                yield
            finally:
                self._current.reset(token)

    def session(self) -> AsyncSession:
        state = self._current.get()
        if state is None:
            raise RuntimeError("the repository is used outside repository.transaction()")
        owner, session = state
        if current_task() is not owner:
            raise RuntimeError("database transaction belongs to another asyncio task")
        return session
