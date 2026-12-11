"""Contract tests with synthetic sessions; real PostgreSQL verification remains required."""

import asyncio
from contextlib import asynccontextmanager

import pytest

from app import db


class FakeSession:
    def __init__(self):
        self.events = []

    async def __aenter__(self):
        self.events.append("open")
        return self

    async def __aexit__(self, *_):
        self.events.append("close")

    @asynccontextmanager
    async def begin(self):
        self.events.append("begin")
        try:
            yield
        except BaseException:
            self.events.append("rollback")
            raise
        else:
            self.events.append("commit")


@pytest.fixture
def database(monkeypatch):
    sessions = []

    def make_session():
        session = FakeSession()
        sessions.append(session)
        return session

    monkeypatch.setattr(db, "session_factory", lambda _: make_session)
    return db.Database(None), sessions


async def test_nested_transaction_joins_same_session(database):
    database, sessions = database
    async with database.transaction():
        outer = database.session()
        async with database.transaction():
            assert database.session() is outer
    assert len(sessions) == 1
    assert sessions[0].events == ["open", "begin", "commit", "close"]
    with pytest.raises(RuntimeError, match="outside"):
        database.session()


async def test_propagated_inner_failure_rolls_back_outer(database):
    database, sessions = database
    with pytest.raises(ValueError, match="synthetic"):
        async with database.transaction():
            async with database.transaction():
                raise ValueError("synthetic")
    assert sessions[0].events == ["open", "begin", "rollback", "close"]
    with pytest.raises(RuntimeError, match="outside"):
        database.session()


async def test_child_task_cannot_use_inherited_session(database):
    database, sessions = database

    async def child():
        with pytest.raises(RuntimeError, match="another asyncio task"):
            database.session()
        with pytest.raises(RuntimeError, match="another asyncio task"):
            async with database.transaction():
                pytest.fail("child transaction must not be entered")

    async with database.transaction():
        await asyncio.create_task(child())
    assert len(sessions) == 1


async def test_concurrent_independent_tasks_get_independent_sessions(database):
    database, sessions = database
    ready = asyncio.Event()
    entered = 0

    async def request():
        nonlocal entered
        async with database.transaction():
            session = database.session()
            entered += 1
            if entered == 2:
                ready.set()
            await asyncio.wait_for(ready.wait(), timeout=2)
            assert database.session() is session
            return session

    first, second = await asyncio.gather(request(), request())
    assert first is not second
    assert len(sessions) == 2


async def test_cancellation_rolls_back_and_closes_session(database):
    database, sessions = database
    entered = asyncio.Event()

    async def request():
        async with database.transaction():
            entered.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(request())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert sessions[0].events == ["open", "begin", "rollback", "close"]
    async with database.transaction():
        assert database.session() is not sessions[0]
