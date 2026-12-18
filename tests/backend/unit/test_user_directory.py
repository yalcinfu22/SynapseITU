import asyncio
from dataclasses import FrozenInstanceError
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from app.auth.user_directory import DirectoryUser, InMemoryUserDirectory, SqlUserDirectory
from app.db import Database


def test_user_status_is_immutable():
    status = DirectoryUser(id=uuid4(), role="student", verified=True, suspended=False)
    with pytest.raises(FrozenInstanceError):
        status.verified = False


async def test_lookup_requires_the_callers_own_transaction():
    # Transaction entry and ownership checks do not open a database connection.
    engine = create_async_engine("postgresql+asyncpg://localhost/unused")
    database = Database(engine)
    directory = SqlUserDirectory(database)
    try:
        with pytest.raises(RuntimeError, match="outside repository.transaction"):
            await directory.get(uuid4())
        async with database.transaction():
            with pytest.raises(RuntimeError, match="belongs to another task"):
                await asyncio.create_task(directory.get(uuid4()))
    finally:
        await engine.dispose()


async def test_in_memory_directory_returns_seeded_user_or_none():
    user = DirectoryUser(id=uuid4(), role="student", verified=True, suspended=False)
    directory = InMemoryUserDirectory([user])
    assert await directory.get(user.id) == user
    assert await directory.get(uuid4()) is None
