import asyncio
from dataclasses import FrozenInstanceError
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from app.auth.user_directory import UserDirectory, UserStatus
from app.db import Database


def test_user_status_is_immutable():
    status = UserStatus(role="student", verified=True, suspended=False)
    with pytest.raises(FrozenInstanceError):
        status.verified = False


async def test_lookup_requires_the_callers_own_transaction():
    # Transaction entry and ownership checks do not open a database connection.
    engine = create_async_engine("postgresql+asyncpg://localhost/unused")
    database = Database(engine)
    directory = UserDirectory(database)
    try:
        with pytest.raises(RuntimeError, match="outside repository.transaction"):
            await directory.lookup(uuid4())
        async with database.transaction():
            with pytest.raises(RuntimeError, match="belongs to another task"):
                await asyncio.create_task(directory.lookup(uuid4(), lock=True))
    finally:
        await engine.dispose()
