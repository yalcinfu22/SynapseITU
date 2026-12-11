# ruff: noqa: F811
"""Disposable acceptance of ``create_app(runtime=...)`` over real PostgreSQL."""

import os
import re
from unittest.mock import AsyncMock
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine
from test_delivery_storage import sql
from test_moderation_storage import (  # noqa: F401
    ADMIN,
    AUTHOR,
    PASSWORD,
    REPORT,
    board_schema,
    delivery_sessions,
    email,
    moderation_db,
)

from app import delivery_worker, main
from app.admin.service import SettingsReader
from app.admin.storage import SessionSettings
from app.ai_search.service import Outcome, Result
from app.main import create_app
from app.runtime import RuntimeConfig

pytestmark = pytest.mark.skipif(
    os.getenv("SYNAPSEITU_TEST_POSTGRES") != "1"
    or os.getenv("SYNAPSEITU_TEST_MODERATION_POSTGRES") != "1",
    reason="Requires separate opt-in for disposable loopback PostgreSQL and the #71 schema",
)
ORIGIN = "https://synapse.example"
BROWSER = {"Origin": ORIGIN, "X-Synapse-Request": "browser"}
RECOVERY = "cd" * 32
ENV = {
    "SYNAPSEITU_RUNTIME": "enabled",
    "SYNAPSEITU_ACCESS_KEY": "ab" * 32,
    "SYNAPSEITU_RECOVERY_KEY": RECOVERY,
    "SYNAPSEITU_TOKEN_ISSUER": "synapse",
    "SYNAPSEITU_TOKEN_AUDIENCE": "synapse-web",
    "SYNAPSEITU_PUBLIC_ORIGIN": ORIGIN,
}
SWITCH = "ai_feature.ai_search"


def make_app(sessions):
    url = sessions.kw["bind"].url
    assert url.host == "127.0.0.1" and url.database.startswith("synapseitu_test_delivery_")
    env = ENV | {"DATABASE_URL": url.render_as_string(hide_password=False)}
    return create_app(runtime=RuntimeConfig.from_env(env))


@pytest.fixture
def api(moderation_db):
    app = make_app(moderation_db)
    with TestClient(app, base_url=ORIGIN) as client:
        yield client


class Browser:
    """An independent cookie jar over the one running application and its one event loop."""

    def __init__(self, client):
        self.client = client
        self.jar = httpx.Cookies()

    def request(self, method, *args, **kwargs):
        self.client.cookies = self.jar
        try:
            return getattr(self.client, method)(*args, **kwargs)
        finally:
            self.jar = self.client.cookies
            self.client.cookies = httpx.Cookies()

    def get(self, *args, **kwargs):
        return self.request("get", *args, **kwargs)

    def post(self, *args, **kwargs):
        return self.request("post", *args, **kwargs)

    def put(self, *args, **kwargs):
        return self.request("put", *args, **kwargs)

    def patch(self, *args, **kwargs):
        return self.request("patch", *args, **kwargs)

    def delete(self, *args, **kwargs):
        return self.request("delete", *args, **kwargs)

    @property
    def app(self):
        return self.client.app


def login(browser, actor, password=PASSWORD):
    return browser.post(
        "/auth/sessions", json={"email": email(actor), "password": password}, headers=BROWSER
    )


def bearer(response):
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def deliver(sessions, mailer=None):
    await sql(
        sessions,
        "UPDATE outbox_events SET available_at=now()-interval '1 second' WHERE outcome IS NULL",
    )
    mailer = mailer or AsyncMock()
    await delivery_worker.process_once(sessions, bytes.fromhex(RECOVERY), mailer, origin=ORIGIN)
    return mailer


async def test_registration_persists_the_user_and_the_delivery_intent_together(api, moderation_db):
    body = {
        "name": "Synthetic Student",
        "email": "new.student@example.edu",
        "password": "synthetic registration passphrase",
        "role": "student",
    }
    api = Browser(api)
    assert api.post("/auth/registrations", json=body, headers=BROWSER).status_code == 201
    count = (
        "SELECT count(*) FROM users WHERE email='new.student@example.edu' AND verified_at IS NULL"
    )
    assert await sql(moderation_db, count) == 1
    topic = "SELECT count(*) FROM outbox_events WHERE topic='auth.verification_requested'"
    assert await sql(moderation_db, topic) == 1
    assert api.post("/auth/registrations", json=body, headers=BROWSER).status_code in (201, 409)
    assert await sql(moderation_db, count) == 1
    assert api.post("/auth/registrations", json=body).status_code == 403  # No browser proof.


async def test_login_refresh_logout_and_protected_routes_use_persisted_sessions(api):
    api = Browser(api)
    first = login(api, AUTHOR)
    assert first.status_code == 201
    me = api.get("/auth/sessions/me", headers=bearer(first))
    assert me.json() == {
        "id": str(AUTHOR.id),
        "role": "student",
        "verified": True,
        "suspended": False,
    }
    assert me.headers["cache-control"] == "no-store"
    assert api.get("/notifications/unread-count", headers=bearer(first)).json() == {"count": 0}
    assert api.get("/notifications/unread-count").status_code == 401
    session = {**BROWSER, "X-Synapse-Session": first.json()["session_id"]}
    second = api.post("/auth/sessions/refresh", headers=session)
    assert second.status_code == 200
    assert api.get("/notifications/unread-count", headers=bearer(second)).status_code == 200
    session = {**BROWSER, "X-Synapse-Session": second.json()["session_id"]}
    assert api.delete("/auth/sessions/current", headers=session).status_code == 204
    assert api.get("/notifications/unread-count", headers=bearer(second)).status_code == 401
    assert api.get("/auth/sessions/me", headers=bearer(second)).status_code == 401
    assert api.post("/auth/sessions/refresh", headers=session).status_code == 401
    assert login(api, AUTHOR, "wrong password value").status_code == 401


async def test_password_recovery_uses_the_outbox_and_revokes_old_credentials(api, moderation_db):
    api = Browser(api)
    old = login(api, AUTHOR)
    request = {"email": email(AUTHOR)}
    assert api.post("/auth/password-resets", json=request, headers=BROWSER).status_code == 202
    assert (
        await sql(
            moderation_db,
            "SELECT count(*) FROM outbox_events WHERE topic='auth.reset_requested'",
        )
        == 1
    )
    mailer = await deliver(moderation_db)
    to, _subject, text = mailer.send.await_args.args
    assert to == email(AUTHOR)
    token = re.search(r"#token=(\S+)", text).group(1)
    new = "synthetic replacement passphrase"
    done = api.post(
        "/auth/password-resets/complete",
        json={"token": token, "password": new},
        headers=BROWSER,
    )
    assert done.status_code == 204
    assert api.get("/notifications/unread-count", headers=bearer(old)).status_code == 401
    assert login(api, AUTHOR).status_code == 401
    assert login(api, AUTHOR, new).status_code == 201


async def test_admin_authorization_and_persisted_switch_changes_drive_ai_search(api, moderation_db):
    admin, student = Browser(api), Browser(api)
    admin_login, student_login = login(admin, ADMIN), login(student, AUTHOR)
    assert api.get("/admin/settings", headers=bearer(student_login)).status_code == 403
    assert api.get("/admin/settings").status_code == 401
    assert api.get("/admin/settings", headers=bearer(admin_login)).status_code == 200
    service = AsyncMock()
    service.run.return_value = Result(Outcome.EMPTY_POOL)
    api.app.state.ai_search_service = service
    run = {"key": str(UUID(int=1))}

    def set_switch(value):
        response = api.patch(
            f"/admin/settings/{SWITCH}", json={"value": value}, headers=bearer(admin_login)
        )
        assert response.status_code == 200

    reader = SettingsReader(SessionSettings(moderation_db))
    assert api.post("/ai-search/runs", json=run, headers=bearer(student_login)).json()[
        "outcome"
    ] == ("switch_off")
    set_switch(True)
    assert await reader.is_on("ai_search")
    ran = api.post("/ai-search/runs", json=run, headers=bearer(student_login))
    assert ran.json()["outcome"] == "empty_pool" and service.run.await_count == 1
    set_switch(False)
    assert not await reader.is_on("ai_search")
    off = api.post("/ai-search/runs", json=run, headers=bearer(student_login))
    assert off.json()["outcome"] == "switch_off" and service.run.await_count == 1
    audit = "SELECT count(*) FROM admin_audit_events WHERE action='settings.update'"
    assert await sql(moderation_db, audit) == 2


async def test_moderation_notice_is_atomic_then_delivered_and_managed_through_the_api(
    api, moderation_db
):
    admin, student = Browser(api), Browser(api)
    admin_login, student_login = login(admin, ADMIN), login(student, AUTHOR)
    resolved = api.patch(
        f"/admin/reports/{REPORT}/resolution",
        json={"action": "warn", "confirmed": True},
        headers=bearer(admin_login),
    )
    assert resolved.status_code == 200
    assert await sql(moderation_db, f"SELECT status FROM reports WHERE id='{REPORT}'") == (
        "resolved"
    )
    assert await sql(moderation_db, "SELECT count(*) FROM admin_audit_events") == 1
    topic = "SELECT count(*) FROM outbox_events WHERE topic='moderation.outcome'"
    assert await sql(moderation_db, topic) == 1
    assert api.get("/notifications/unread-count", headers=bearer(student_login)).json() == {
        "count": 0
    }
    await deliver(moderation_db)
    assert api.get("/notifications/unread-count", headers=bearer(student_login)).json() == {
        "count": 1
    }
    (item,) = api.get("/notifications", headers=bearer(student_login)).json()["items"]
    marked = api.put(f"/notifications/{item['id']}/read", headers=bearer(student_login))
    assert marked.status_code == 200
    assert api.get("/notifications/unread-count", headers=bearer(student_login)).json() == {
        "count": 0
    }
    category = "moderation_outcomes"
    off = api.put(
        f"/notifications/preferences/{category}",
        json={"enabled": False},
        headers=bearer(student_login),
    )
    assert off.status_code == 200
    prefs = api.get("/notifications/preferences", headers=bearer(student_login)).json()["items"]
    assert any(p["category"] == category and p["enabled"] is False for p in prefs)
    assert api.get("/notifications", headers=bearer(admin_login)).json()["items"] == []


async def test_account_deletion_is_unavailable_in_the_runtime(api):
    token = bearer(login(Browser(api), AUTHOR))
    body = {"confirmed": True, "password": PASSWORD}
    assert (
        api.post("/auth/account-deletions", json=body, headers=BROWSER | token).status_code == 404
    )


async def test_the_shared_engine_is_released_when_the_application_stops(moderation_db, monkeypatch):
    engines, disposed = [], []
    real_create, real_dispose = main.create_engine, AsyncEngine.dispose

    def spy_create(url):
        engines.append(real_create(url))
        return engines[-1]

    async def spy_dispose(self, close=True):
        disposed.append(self)
        await real_dispose(self, close)

    monkeypatch.setattr(main, "create_engine", spy_create)
    monkeypatch.setattr(AsyncEngine, "dispose", spy_dispose)
    app = make_app(moderation_db)
    with TestClient(app, base_url=ORIGIN) as client:
        admin = login(Browser(client), ADMIN)
        assert client.get("/admin/settings", headers=bearer(admin)).status_code == 200
        assert client.get("/notifications/unread-count", headers=bearer(admin)).status_code == 200
        assert disposed == []
    assert len(engines) == 1  # One engine served the auth, admin and notification modules.
    assert disposed == engines and engines[0].pool.checkedout() == 0
    with pytest.raises(RuntimeError), TestClient(app, base_url=ORIGIN):
        raise RuntimeError("shut down on failure")
    assert disposed == [engines[0], engines[0]]  # Disposed again on the exceptional exit.


async def test_logging_in_as_another_account_in_one_browser_retires_the_previous_session(api):
    browser = Browser(api)
    first = login(browser, AUTHOR)
    assert api.get("/auth/sessions/me", headers=bearer(first)).status_code == 200
    second = login(browser, ADMIN)
    assert second.status_code == 201
    assert api.get("/auth/sessions/me", headers=bearer(first)).status_code == 401
    assert api.get("/auth/sessions/me", headers=bearer(second)).json()["role"] == "admin"
    # A separate browser keeps its own session untouched.
    other = Browser(api)
    third = login(other, AUTHOR)
    assert login(browser, ADMIN).status_code == 201
    assert api.get("/auth/sessions/me", headers=bearer(third)).status_code == 200
