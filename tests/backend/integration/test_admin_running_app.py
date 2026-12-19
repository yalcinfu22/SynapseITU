"""The administration of the running application on PostgreSQL (WBS-2.2; FR-14, FR-16).

Two things that the module of WBS-2.2 needs from the application: its routes are mounted, and
a first administrator exists. "Admin accounts are created by the team, not by
self-registration" (Requirements Specification, access rules; US-01): the grant command is
the team's way.
"""

from uuid import uuid4

import pytest
from app.credits.profile_runtime import SettingsSnapshots
from fastapi.testclient import TestClient
from postgres import add_user, drop_database, new_database, query, requires_postgres, url

from app.admin.grant import grant_admin
from app.admin.service import SettingsReader
from app.auth.current_user import CurrentUser, authenticate
from app.db import Database, create_engine, session_factory
from app.main import create_app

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


def test_the_admin_routes_answer_an_admin_and_refuse_a_student(database):
    admin = person(database, "admin", f"admin-{uuid4().hex[:6]}@itu.edu.tr")
    student = person(database, "student", f"student-{uuid4().hex[:6]}@itu.edu.tr")
    app = create_app(database_url=url(database))
    current = {"user": student}
    app.dependency_overrides[authenticate] = lambda: current["user"]
    with TestClient(app) as client:
        for path in ("/admin/users", "/admin/settings", "/admin/audit-events"):
            assert client.get(path).status_code == 403, path

        current["user"] = admin
        users = client.get("/admin/users", params={"limit": 20})
        assert users.status_code == 200, users.text
        assert {str(admin.id), str(student.id)} <= {item["id"] for item in users.json()["items"]}
        assert client.get("/admin/settings").status_code == 200
        assert client.get("/admin/audit-events").status_code == 200


async def test_a_switch_set_through_the_admin_route_is_the_switch_that_the_features_read(
    database,
):
    admin = person(database, "admin", f"admin-{uuid4().hex[:6]}@itu.edu.tr")
    app = create_app(database_url=url(database))
    app.dependency_overrides[authenticate] = lambda: admin
    engine = create_engine(url(database))
    reader = SettingsReader(SettingsSnapshots(session_factory(engine)))
    try:
        query(database, "DELETE FROM app_settings WHERE key = 'ai_feature.ai_search'")
        assert await reader.is_on("ai_search") is False
        with TestClient(app) as client:
            changed = client.patch("/admin/settings/ai_feature.ai_search", json={"value": True})
            assert changed.status_code in (200, 204), changed.text
        assert await reader.is_on("ai_search") is True
    finally:
        await engine.dispose()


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
