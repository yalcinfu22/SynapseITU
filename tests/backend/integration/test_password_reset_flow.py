"""FR-07 through the mounted application and real PostgreSQL (SMTP capture double)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from postgres import alembic, drop_database, new_database, query, requires_postgres, url

from app.auth.passwords import hash_password
from app.auth.runtime import AuthSettings
from app.mailer import MailDeliveryError
from app.main import create_app

pytestmark = requires_postgres
ORIGIN = "https://synapse.example"
BROWSER = {"Origin": ORIGIN, "X-Synapse-Request": "browser"}
EMAIL = "synthetic-reset@example.edu"
OLD = "synthetic old password"
NEW = "synthetic new password"
RESET = "/auth/password-resets"
SETTINGS = AuthSettings.from_env(
    {
        "AUTH_SIGNING_KEY": "k" * 32,
        "AUTH_RESET_DELIVERY_KEY": "r" * 32,
        "AUTH_ISSUER": "synapseitu",
        "AUTH_AUDIENCE": "synapseitu-api",
        "AUTH_BROWSER_ORIGIN": ORIGIN,
    }
)


class Outgoing:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str, str]] = []
        self.fail = False

    async def send(self, to: str, subject: str, text: str) -> None:
        self.messages.append((to, subject, text))
        if self.fail:
            raise MailDeliveryError("synthetic uncertain delivery")


@pytest.fixture
def database(monkeypatch):
    async def no_worker(worker):
        # The test explicitly drives each round after requests to avoid timing races.
        return None

    monkeypatch.setattr("app.auth.runtime.deliver_reset_mails", no_worker)
    monkeypatch.setattr("app.auth.runtime.DELIVERY_INTERVAL_S", 3600)
    name = new_database()
    try:
        query(
            name,
            "INSERT INTO users (id, email, name, password_hash, role) "
            "VALUES ($1,$2,$3,$4,'student')",
            uuid4(),
            EMAIL,
            "Synthetic Reset",
            hash_password(OLD),
        )
        yield name
    finally:
        drop_database(name)


def token_from(message):
    return message[2].split("#token=", 1)[1].splitlines()[0]


def test_reset_refresh_revocation_unknown_identity_and_replay(database):
    mailer = Outgoing()
    app = create_app(database_url=url(database), auth=SETTINGS, mailer=mailer)
    with TestClient(app, base_url=ORIGIN) as client:
        login = client.post(
            "/auth/sessions", json={"email": EMAIL, "password": OLD}, headers=BROWSER
        )
        assert login.status_code == 201
        access = login.json()["access_token"]
        sid = login.json()["session_id"]
        cookie = client.cookies.get("__Host-synapse-refresh")
        assert cookie

        assert client.post(RESET, json={"email": EMAIL}).status_code == 403
        for email in (EMAIL, "unknown@example.edu"):
            response = client.post(RESET, json={"email": email}, headers=BROWSER)
            assert response.status_code == 202 and not response.content
        assert query(database, "SELECT count(*) FROM password_reset_jobs")[0][0] == 2
        assert query(database, "SELECT count(*) FROM auth_tokens WHERE purpose='reset'")[0][0] == 1
        assert mailer.messages == []
        for _ in range(2):
            assert client.portal.call(app.state.reset_delivery_worker.deliver_one)
        assert not client.portal.call(app.state.reset_delivery_worker.deliver_one)
        [message] = mailer.messages
        assert message[0] == EMAIL
        credential = token_from(message)
        assert len(credential) == 43
        assert credential not in repr(query(database, "SELECT * FROM auth_tokens"))

        body = {"token": credential, "password": NEW}
        result = client.post(RESET + "/complete", json=body, headers=BROWSER)
        assert result.status_code == 204
        assert client.cookies.get("__Host-synapse-refresh") is None
        assert client.post(RESET + "/complete", json=body, headers=BROWSER).status_code == 422
        previous = client.get("/auth/sessions/me", headers={"Authorization": "Bearer " + access})
        assert previous.status_code == 401
        client.cookies.set("__Host-synapse-refresh", cookie, path="/")
        refresh = client.post(
            "/auth/sessions/refresh", headers={**BROWSER, "X-Synapse-Session": sid}
        )
        assert refresh.status_code == 401
        client.cookies.clear()
        old_login = client.post(
            "/auth/sessions", json={"email": EMAIL, "password": OLD}, headers=BROWSER
        )
        assert old_login.status_code == 401
        new_login = client.post(
            "/auth/sessions", json={"email": EMAIL, "password": NEW}, headers=BROWSER
        )
        assert new_login.status_code == 201


def test_retry_reuses_original_link_and_expired_tokens_are_not_sent(database):
    mailer = Outgoing()
    app = create_app(database_url=url(database), auth=SETTINGS, mailer=mailer)
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.post(RESET, json={"email": EMAIL}, headers=BROWSER).status_code == 202
        mailer.fail = True
        assert client.portal.call(app.state.reset_delivery_worker.deliver_one)
        assert not client.portal.call(app.state.reset_delivery_worker.deliver_one)
        query(database, "UPDATE password_reset_jobs SET available_at=clock_timestamp()")
        mailer.fail = False
        assert client.portal.call(app.state.reset_delivery_worker.deliver_one)
        assert len(mailer.messages) == 2
        assert token_from(mailer.messages[0]) == token_from(mailer.messages[1])
        assert query(database, "SELECT count(*) FROM password_reset_jobs")[0][0] == 0

        assert client.post(RESET, json={"email": EMAIL}, headers=BROWSER).status_code == 202
        query(
            database,
            "UPDATE auth_tokens SET expires_at=$1 WHERE purpose='reset'",
            datetime.now(UTC) - timedelta(seconds=1),
        )
        assert client.portal.call(app.state.reset_delivery_worker.deliver_one)
        assert len(mailer.messages) == 2
        assert query(database, "SELECT count(*) FROM password_reset_jobs")[0][0] == 0
        expired = client.post(
            RESET + "/complete",
            json={"token": token_from(mailer.messages[0]), "password": NEW},
            headers=BROWSER,
        )
        assert expired.status_code == 422


def test_reset_migration_round_trip(database):
    # Target the reset migration itself, even when later revisions exist.
    alembic(database, "downgrade", "cv_summary_jobs")
    assert query(database, "SELECT version_num FROM alembic_version")[0][0] == "cv_summary_jobs"
    assert query(database, "SELECT to_regclass('password_reset_jobs')")[0][0] is None
    assert query(database, "SELECT email FROM users")[0][0] == EMAIL
    alembic(database, "upgrade", "password_reset_jobs")
    assert query(database, "SELECT version_num FROM alembic_version")[0][0] == "password_reset_jobs"
    assert query(database, "SELECT count(*) FROM password_reset_jobs")[0][0] == 0
    # Restore the complete current schema, also checking later migrations reapply.
    alembic(database, "upgrade", "head")
    assert query(database, "SELECT count(*) FROM password_reset_jobs")[0][0] == 0
    assert query(database, "SELECT email FROM users")[0][0] == EMAIL


async def test_reset_claim_fences_stale_acknowledgement(database):
    from app.auth.reset_delivery import ResetDeliveryWorker
    from app.auth.tokens import generate_opaque_token
    from app.db import create_engine, session_factory

    engine = create_engine(url(database))
    try:
        nonce = generate_opaque_token()
        query(database, "INSERT INTO password_reset_jobs(nonce) VALUES ($1)", nonce)
        worker = ResetDeliveryWorker(session_factory(engine), b"r" * 32, Outgoing(), ORIGIN)
        first = await worker.claim()
        assert first is not None and first.nonce == nonce
        assert await worker.claim() is None
        query(database, "UPDATE password_reset_jobs SET available_at=clock_timestamp()")
        second = await worker.claim()
        assert second is not None and second.owner != first.owner
        await worker.finish(first)
        assert query(database, "SELECT count(*) FROM password_reset_jobs")[0][0] == 1
        await worker.finish(second)
        assert query(database, "SELECT count(*) FROM password_reset_jobs")[0][0] == 0
    finally:
        await engine.dispose()
