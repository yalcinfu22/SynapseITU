"""The command for the first administrator, on PostgreSQL (WBS-2.2; FR-16).

"Admin accounts are created by the team, not by self-registration" (Requirements
Specification, access rules; US-01): the grant command is the team's way. The admin routes
are mounted by #200.
"""

from uuid import uuid4

import pytest
from postgres import add_user, drop_database, new_database, query, requires_postgres, url

from app.admin.grant import grant_admin
from app.auth.current_user import CurrentUser
from app.db import Database, create_engine

pytestmark = requires_postgres


@pytest.fixture(scope="module")
def database():
    name = new_database()
    yield name
    drop_database(name)


def person(database, role, email):
    user = CurrentUser(id=uuid4(), role=role, verified=True)
    add_user(database, user.id, role)
    query(
        database, "UPDATE users SET email = $2, verified_at = now() WHERE id = $1", user.id, email
    )
    return user


async def test_the_grant_command_makes_a_registered_account_an_admin_once(database):
    email = f"lead-{uuid4().hex[:6]}@itu.edu.tr"
    user = person(database, "owner", email)
    engine = create_engine(url(database))
    try:
        db = Database(engine)
        assert "is now an administrator" in await grant_admin(db, f"  {email.upper()} ")
        assert "already" in await grant_admin(db, email)
        with pytest.raises(ValueError, match="No account"):
            await grant_admin(db, "nobody@itu.edu.tr")
    finally:
        await engine.dispose()

    [row] = query(database, "SELECT role FROM users WHERE id = $1", user.id)
    assert row["role"] == "admin"
    assert (
        query(
            database, "SELECT count(*) AS n FROM users WHERE role = 'admin' AND email = $1", email
        )[0]["n"]
        == 1
    )


async def test_the_grant_command_refuses_a_suspended_account(database):
    email = f"gone-{uuid4().hex[:6]}@itu.edu.tr"
    user = person(database, "student", email)
    query(database, "UPDATE users SET suspended_at = now() WHERE id = $1", user.id)
    engine = create_engine(url(database))
    try:
        with pytest.raises(ValueError, match="suspended"):
            await grant_admin(Database(engine), email)
    finally:
        await engine.dispose()
    assert query(database, "SELECT role FROM users WHERE id = $1", user.id)[0]["role"] == "student"


async def test_the_grant_command_refuses_an_account_that_is_not_verified(database):
    email = f"new-{uuid4().hex[:6]}@itu.edu.tr"
    user = person(database, "student", email)
    query(database, "UPDATE users SET verified_at = NULL WHERE id = $1", user.id)
    engine = create_engine(url(database))
    try:
        with pytest.raises(ValueError, match="not verified"):
            await grant_admin(Database(engine), email)
    finally:
        await engine.dispose()
    assert query(database, "SELECT role FROM users WHERE id = $1", user.id)[0]["role"] == "student"
