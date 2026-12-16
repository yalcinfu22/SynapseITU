"""The PostgreSQL connection of the backend (ADR-0003).

``DATABASE_URL`` is the same variable that Compose gives the backend (WBS-14.6) and that the
migrations read (``backend/migrations/env.py``). Without it, the app has no storage and the
modules that need it answer 503 ``not_configured`` (Design Spec, Section 2, R3).

The pool is bounded and its limits can be set per environment; the defaults are for one
backend container (review of #68). Measure them in the assembled system before changing them.
"""

import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass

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


@dataclass(frozen=True)
class PoolSettings:
    size: int = 5  # connections kept open
    max_overflow: int = 5  # extra connections under load, closed again afterwards
    timeout_s: float = 10  # waiting for a free connection; then the request fails
    connect_timeout_s: float = 10  # opening a new connection to PostgreSQL

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "PoolSettings":
        env = os.environ if env is None else env
        d = cls()
        return cls(
            size=int(env.get("DB_POOL_SIZE", d.size)),
            max_overflow=int(env.get("DB_POOL_MAX_OVERFLOW", d.max_overflow)),
            timeout_s=float(env.get("DB_POOL_TIMEOUT_SECONDS", d.timeout_s)),
            connect_timeout_s=float(env.get("DB_CONNECT_TIMEOUT_SECONDS", d.connect_timeout_s)),
        )


def create_engine(database_url: str, pool: PoolSettings | None = None) -> AsyncEngine:
    pool = pool or PoolSettings.from_env()
    return create_async_engine(
        async_database_url(database_url),
        # A connection dropped by a database restart is replaced, not reused.
        pool_pre_ping=True,
        pool_size=pool.size,
        max_overflow=pool.max_overflow,
        pool_timeout=pool.timeout_s,
        connect_args={"timeout": pool.connect_timeout_s},
        # The PostgreSQL default, stated so the locking reads of the repositories can rely on
        # it (every statement sees the rows committed before it started).
        isolation_level="READ COMMITTED",
        # Errors and logs show the SQL but never the values: those can be password hashes,
        # tokens or personal data once the auth and profile modules use this engine.
        hide_parameters=True,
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
        self._current: ContextVar[AsyncSession | None] = ContextVar(
            f"database_session_{id(self)}", default=None
        )

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        if self._current.get() is not None:  # join the outer transaction
            yield
            return
        async with self._sessions() as session, session.begin():
            token = self._current.set(session)
            try:
                yield
            finally:
                self._current.reset(token)

    def session(self) -> AsyncSession:
        session = self._current.get()
        if session is None:
            raise RuntimeError("the repository is used outside repository.transaction()")
        return session
