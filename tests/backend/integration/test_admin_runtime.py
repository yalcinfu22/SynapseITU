"""Exercise the application-mounted routes with real sessions and PostgreSQL."""

from secrets import token_bytes
from uuid import uuid4

import httpx
from postgres import drop_database, new_database, query, requires_postgres, url

from app.auth.browser import CookieTransport
from app.auth.passwords import hash_password
from app.auth.runtime import AuthSettings
from app.auth.tokens import AccessTokenConfig
from app.main import create_app

ORIGIN = "https://synapse.example"
PASSWORD = "runtime-smoke-test-password"


def account(database, role):
    user_id = uuid4()
    email = f"{user_id}@example.test"
    query(
        database,
        "INSERT INTO users(id, email, name, password_hash, role, verified_at) "
        "VALUES ($1, $2, 'Runtime smoke', $3, $4, now())",
        user_id,
        email,
        hash_password(PASSWORD),
        role,
    )
    return user_id, email


async def login(client, email):
    client.cookies.clear()
    response = await client.post(
        "/auth/sessions",
        headers={"Origin": ORIGIN, "X-Synapse-Request": "browser"},
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@requires_postgres
async def test_admin_runtime_routes():
    database = new_database()
    try:
        app = create_app(
            database_url=url(database),
            auth=AuthSettings(
                AccessTokenConfig(token_bytes(32), "smoke", "smoke"), CookieTransport(ORIGIN)
            ),
        )
        async with app.router.lifespan_context(app):
            admin_id, admin_email = account(database, "admin")
            student_id, student_email = account(database, "student")
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=ORIGIN
            ) as api:
                admin = await login(api, admin_email)
                student = await login(api, student_email)
                for path in ("/admin/users", "/admin/settings", "/admin/audit-events"):
                    assert (await api.get(path)).status_code == 401
                    assert (await api.get(path, headers=student)).status_code == 403
                    result = await api.get(path, headers=admin)
                    assert result.status_code == 200, result.text
                    assert result.headers["Cache-Control"] == "no-store"

                assert (
                    await api.patch(
                        "/admin/settings/monthly_limit",
                        headers=student,
                        json={"value": 23},
                    )
                ).status_code == 403
                changed = await api.patch(
                    "/admin/settings/monthly_limit",
                    headers=admin,
                    json={"value": 23},
                )
                assert changed.status_code == 200, changed.text
                assert (
                    query(
                        database, "SELECT value::int FROM app_settings WHERE key='monthly_limit'"
                    )[0][0]
                    == 23
                )

                role = await api.patch(
                    f"/admin/users/{student_id}/role",
                    headers=admin,
                    json={"confirmed": True, "role": "owner"},
                )
                assert role.status_code == 200, role.text
                assert (
                    query(database, "SELECT role FROM users WHERE id=$1", student_id)[0][0]
                    == "owner"
                )
                audit = await api.get(
                    "/admin/audit-events", headers=admin, params={"admin_id": str(admin_id)}
                )
                assert audit.status_code == 200, audit.text
                items = audit.json()["items"]
                assert {item["target_ref"] for item in items} == {"monthly_limit", str(student_id)}
                detail = await api.get(f"/admin/audit-events/{items[0]['id']}", headers=admin)
                assert detail.status_code == 200, detail.text
                assert detail.json() == items[0]
    finally:
        drop_database(database)
