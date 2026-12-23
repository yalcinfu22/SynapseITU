"""The PostgreSQL connection of the backend (ADR-0003).

``DATABASE_URL`` is the same variable that Compose gives the backend (WBS-14.6) and that the
migrations read (``backend/migrations/env.py``). Without it, the app has no storage and the
modules that need it answer 503 ``not_configured`` (Design Spec, Section 2, R3).

The pool is bounded and its limits can be set per environment; the defaults are for one
backend container (review of #68). Measure them in the assembled system before changing them.
"""

import asyncio
import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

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


class RollbackOnly(RuntimeError):
    """A step inside the transaction failed and its error was caught; the transaction was
    rolled back instead of committed (review of #70)."""


@dataclass(eq=False)
class _Unit:
    """One open transaction: its session, the task that owns it and whether it may commit."""

    session: AsyncSession
    owner: asyncio.Task | None
    active: bool = True
    # One flag per open savepoint (the first is the transaction itself): a failed step marks
    # the innermost one, which then cannot commit.
    failed: list[bool] = field(default_factory=lambda: [False])


class Database:
    """One transaction that every module's repository shares (ADR-0003).

    A service method opens ``transaction()``; each repository then reads and writes through
    ``session()``. A transaction opened inside another one joins it, so a change in one module
    and the changes it causes in another (publishing an opportunity and creating its board,
    WBS-14.7) are saved together or not at all. The rules (review of #70):

    - **Only the owner commits.** The outermost ``transaction()`` commits when its block ends
      normally and rolls back on any exception, including cancellation.
    - **A failed joined step spoils the whole transaction.** If an exception leaves a joined
      ``transaction()`` block, the transaction can no longer commit, even when a caller
      catches the exception: it is rolled back and ``RollbackOnly`` is raised. A step that is
      allowed to fail runs in ``savepoint()``, which undoes only that step.
    - **One task, one session.** A transaction belongs to the task that opened it. A task
      started inside it (``asyncio.create_task``) cannot join it or use its session; it opens
      ``independent_transaction()``, which commits on its own. A session cannot be used after
      its transaction has ended, and such a task cannot open an implicit new transaction either.
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._sessions = session_factory(engine)
        self._current: ContextVar[_Unit | None] = ContextVar(
            f"database_unit_{id(self)}", default=None
        )

    def _owned(self) -> _Unit | None:
        """The open transaction of this task, or None when the task is outside any.

        A task started inside a transaction inherits it. Once that transaction has ended, the
        task must not silently start a new one that commits on its own: that work belonged to
        the transaction that ended (second review of #70). The task that opened a transaction
        never sees it ended: leaving the transaction resets its own context.
        """
        unit = self._current.get()
        if unit is None:
            return None
        if not unit.active:
            raise RuntimeError(
                "used outside its transaction: the transaction this task was started in has "
                "ended; use independent_transaction() for work that commits on its own"
            )
        if unit.owner is not asyncio.current_task():
            raise RuntimeError(
                "this transaction belongs to another task; use independent_transaction()"
            )
        return unit

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        unit = self._owned()
        if unit is None:
            async with self._top_level():
                yield
            return
        try:  # join the transaction of this task
            yield
        except BaseException:
            unit.failed[-1] = True
            raise

    @asynccontextmanager
    async def independent_transaction(self) -> AsyncIterator[None]:
        """A transaction of its own, even inside another one: for a background task or a
        worker whose writes must commit separately (for example claiming a job before
        processing it). Never use it to work around a failed step of the caller."""
        async with self._top_level():
            yield

    @asynccontextmanager
    async def snapshot(self) -> AsyncIterator[None]:
        """A read-only transaction of its own in which every statement sees the same committed
        data (REPEATABLE READ): for a reader that must not see a change in the middle, such as
        the data export (review of #183). The usual READ COMMITTED of ``transaction()`` stays
        as it is for every other module. It cannot join an open transaction, because the
        isolation level is fixed when a transaction starts."""
        if self._current.get() is not None:
            raise RuntimeError("snapshot() starts its own transaction; open it outside one")
        async with self._top_level():
            # Before the first statement, so the transaction starts with these options.
            await self.session().connection(
                execution_options={
                    "isolation_level": "REPEATABLE READ",
                    "postgresql_readonly": True,
                }
            )
            yield

    @asynccontextmanager
    async def savepoint(self) -> AsyncIterator[None]:
        """Inside a transaction: a step that may fail without spoiling the transaction. On an
        exception, only the step's changes are undone and the exception is raised again."""
        unit = self._owned()
        if unit is None:
            raise RuntimeError("savepoint() needs an open transaction()")
        unit.failed.append(False)
        try:
            async with unit.session.begin_nested():
                yield
                if unit.failed[-1]:  # a joined step inside failed and was caught
                    raise RollbackOnly("a step inside the savepoint failed")
        finally:
            unit.failed.pop()

    @asynccontextmanager
    async def _top_level(self) -> AsyncIterator[None]:
        async with self._sessions() as session:
            unit = _Unit(session, asyncio.current_task())
            token = self._current.set(unit)
            try:
                async with session.begin():  # commits at the end, rolls back on exceptions
                    yield
                    if unit.failed[0]:
                        raise RollbackOnly(
                            "a step of this transaction failed and its error was caught"
                        )
            finally:
                unit.active = False
                self._current.reset(token)

    def session(self) -> AsyncSession:
        unit = self._owned()
        if unit is None:
            raise RuntimeError("the repository is used outside repository.transaction()")
        return unit.session
