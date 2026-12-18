from uuid import uuid4

import pytest
from postgres import add_user, drop_database, new_database, query, requires_postgres, url
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.auth.user_directory import UserDirectory, UserStatus
from app.db import Database, create_engine

pytestmark = requires_postgres


@pytest.fixture(scope="module")
def database():
    name = new_database("001")
    yield name
    drop_database(name)


@pytest.fixture
async def db(database):
    engine = create_engine(url(database))
    yield Database(engine)
    await engine.dispose()


@pytest.mark.parametrize(
    ("role", "verified", "suspended"),
    [("student", True, False), ("owner", False, False), ("admin", False, True)],
)
async def test_lookup_reads_user_status(database, db, role, verified, suspended):
    user_id = uuid4()
    add_user(database, user_id, role)
    query(
        database,
        """UPDATE users SET verified_at = CASE WHEN $2 THEN now() END,
               suspended_at = CASE WHEN $3 THEN now() END WHERE id = $1""",
        user_id,
        verified,
        suspended,
    )
    directory = UserDirectory(db)
    async with db.transaction():
        assert await directory.lookup(user_id) == UserStatus(role, verified, suspended)
        assert await directory.lookup(uuid4(), lock=True) is None


async def test_recipient_lock_blocks_status_writes_but_allows_foreign_key_inserts(database, db):
    user_id = uuid4()
    add_user(database, user_id, "student")
    directory = UserDirectory(db)
    suspend = text("UPDATE users SET suspended_at = now() WHERE id = :user_id")
    params = {"user_id": user_id}

    async with db.transaction():
        assert await directory.lookup(user_id, lock=True) == UserStatus("student", False, False)
        # A downstream writer can acquire the same lock again in this transaction.
        assert await directory.lookup(user_id, lock=True) is not None

        with pytest.raises(DBAPIError) as error:
            async with db.independent_transaction():
                await db.session().execute(text("SET LOCAL lock_timeout = '250ms'"))
                await db.session().execute(suspend, params)
        assert error.value.orig.sqlstate == "55P03"

        async with db.independent_transaction():
            await db.session().execute(text("SET LOCAL lock_timeout = '250ms'"))
            await db.session().execute(
                text("INSERT INTO student_profiles (user_id) VALUES (:user_id)"), params
            )

    async with db.transaction():
        await db.session().execute(text("SET LOCAL lock_timeout = '250ms'"))
        await db.session().execute(suspend, params)
        assert await directory.lookup(user_id) == UserStatus("student", False, True)
