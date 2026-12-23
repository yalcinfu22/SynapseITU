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
async def test_notification_runtime_routes():
    database = new_database()
    try:
        app = create_app(
            database_url=url(database),
            auth=AuthSettings(
                AccessTokenConfig(token_bytes(32), "smoke", "smoke"), CookieTransport(ORIGIN)
            ),
        )
        async with app.router.lifespan_context(app):
            recipient_id, recipient_email = account(database, "student")
            _, other_email = account(database, "student")
            item_id = uuid4()
            query(
                database,
                "INSERT INTO notification_receipts (recipient_id, event_key, outcome) "
                "VALUES ($1, 'runtime-smoke', 'created')",
                recipient_id,
            )
            query(
                database,
                "INSERT INTO notifications (id, recipient_id, event_key, kind, object_kind, object_id, created_at) "
                "VALUES ($1, $2, 'runtime-smoke', 'answer', 'post', $3, now())",
                item_id,
                recipient_id,
                uuid4(),
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=ORIGIN
            ) as api:
                recipient = await login(api, recipient_email)
                other = await login(api, other_email)
                assert (await api.get("/notifications")).status_code == 401
                inbox = await api.get("/notifications", headers=recipient)
                assert inbox.status_code == 200, inbox.text
                assert inbox.headers["Cache-Control"] == "no-store"
                assert [item["id"] for item in inbox.json()["items"]] == [str(item_id)]
                assert (await api.get("/notifications", headers=other)).json() == {"items": []}
                assert (await api.get("/notifications/unread-count", headers=recipient)).json() == {
                    "count": 1
                }

                read_path = f"/notifications/{item_id}/read"
                assert (await api.put(read_path, headers=other)).status_code == 404
                assert (
                    query(database, "SELECT read_at FROM notifications WHERE id=$1", item_id)[0][0]
                    is None
                )
                marked = await api.put(read_path, headers=recipient)
                assert marked.status_code == 200, marked.text
                assert (
                    query(database, "SELECT read_at FROM notifications WHERE id=$1", item_id)[0][0]
                    is not None
                )
                assert (await api.get("/notifications/unread-count", headers=recipient)).json() == {
                    "count": 0
                }

                preferences = await api.get("/notifications/preferences", headers=recipient)
                assert preferences.status_code == 200, preferences.text
                category = preferences.json()["items"][0]["category"]
                updated = await api.put(
                    f"/notifications/preferences/{category}",
                    headers=recipient,
                    json={"enabled": False},
                )
                assert updated.status_code == 200, updated.text
                assert (
                    query(
                        database,
                        "SELECT enabled FROM notification_preferences WHERE user_id=$1 AND event_type=$2",
                        recipient_id,
                        category,
                    )[0][0]
                    is False
                )
                for headers, enabled in ((recipient, False), (other, True)):
                    result = await api.get("/notifications/preferences", headers=headers)
                    assert result.status_code == 200, result.text
                    expected = {"category": category, "enabled": enabled, "email": True}
                    assert expected in result.json()["items"]

                # The e-mail switch is its own write and leaves the in-app switch alone.
                path = f"/notifications/preferences/{category}/email"
                assert (await api.put(path, json={"enabled": False})).status_code == 401
                email = await api.put(path, headers=recipient, json={"enabled": False})
                assert email.status_code == 200, email.text
                assert email.json() == {"category": category, "enabled": False, "email": False}
                assert query(
                    database,
                    "SELECT enabled, email_enabled FROM notification_preferences "
                    "WHERE user_id=$1 AND event_type=$2",
                    recipient_id,
                    category,
                )[0] == (False, False)
                other_view = await api.get("/notifications/preferences", headers=other)
                expected = {"category": category, "enabled": True, "email": True}
                assert expected in other_view.json()["items"]
    finally:
        drop_database(database)
