"""Register, verify by the mailed link and log in, on PostgreSQL through the application
(WBS-1.1, WBS-1.2; Search Path).

The real routes, services, repositories and tables. Only the SMTP transport is replaced by a
mailer that keeps the messages (the SMTP adapter has its own tests).

    docker compose up -d --wait db
    cd backend
    SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest
"""

import re
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from postgres import add_user, drop_database, new_database, query, requires_postgres, url

from app.auth.runtime import AuthSettings
from app.db import Database, create_engine
from app.main import create_app
from app.verification.db_store import SqlAccounts, SqlOutbox

pytestmark = requires_postgres


@pytest.fixture(autouse=True)
def no_second_delivery_round(monkeypatch):
    """The delivery loop of the application runs once at the start (nothing is due then). The
    tests call the next rounds themselves, so the loop must not send in between."""
    monkeypatch.setattr("app.auth.runtime.DELIVERY_INTERVAL_S", 3600)


UI = "http://localhost:3000"
BROWSER = {"Origin": UI, "X-Synapse-Request": "browser"}
PASSWORD = "a synthetic password 42"
SETTINGS = AuthSettings.from_env(
    {
        "AUTH_SIGNING_KEY": "k" * 32,
        "AUTH_ISSUER": "synapseitu",
        "AUTH_AUDIENCE": "synapseitu-api",
        "AUTH_BROWSER_ORIGIN": UI,
        "AUTH_LOCAL_DEVELOPMENT": "true",
    }
)


class Outgoing:
    """A mailer that keeps what it gets."""

    def __init__(self) -> None:
        self.messages: list[tuple[str, str, str]] = []

    async def send(self, to: str, subject: str, text: str) -> None:
        self.messages.append((to, subject, text))


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_a_student_registers_verifies_by_the_mailed_link_and_logs_in():
    name = new_database()
    try:
        query(
            name, "INSERT INTO institutions (id, name) VALUES ($1, 'ITU')", institution := uuid4()
        )
        query(
            name,
            "INSERT INTO institution_domains (domain, institution_id) VALUES ('itu.edu.tr', $1)",
            institution,
        )
        mailer = Outgoing()
        app = create_app(database_url=url(name), auth=SETTINGS, mailer=mailer)
        account = {
            "email": "Elif@Std.ITU.edu.tr",
            "name": "Synthetic Student",
            "password": PASSWORD,
            "role": "student",
        }
        with TestClient(app, base_url="http://localhost:8000") as client:
            registered = client.post("/auth/registrations", json=account, headers=BROWSER)
            assert registered.status_code == 201, registered.text
            # One delivery job is written with the account, and no mail is sent in the request.
            assert query(name, "SELECT count(*) FROM verification_jobs")[0][0] == 1
            assert mailer.messages == []
            again = client.post("/auth/registrations", json=account, headers=BROWSER)
            assert again.status_code in (201, 409)  # the answer must not make a second account
            assert query(name, "SELECT count(*) FROM users")[0][0] == 1

            login = {"email": "elif@std.itu.edu.tr", "password": PASSWORD}
            first = client.post("/auth/sessions", json=login, headers=BROWSER)
            assert first.status_code == 201, first.text
            token = first.json()["access_token"]
            assert (
                client.get("/auth/sessions/me", headers=bearer(token)).json()["verified"] is False
            )

            # The delivery step of the application sends the mail with the link.
            assert client.portal.call(app.state.verification_service.deliver_due) == 1
            [(to, _subject, text)] = mailer.messages
            assert to == "elif@std.itu.edu.tr"
            link = re.search(r"http://localhost:3000/verify\?token=(\S+)", text)
            assert link, text
            assert client.portal.call(app.state.verification_service.deliver_due) == 0  # once

            wrong = client.post("/auth/verify", json={"token": "x" * 43})
            assert wrong.status_code == 400, wrong.text
            verified = client.post("/auth/verify", json={"token": link.group(1)})
            assert verified.status_code == 200 and verified.json() == {"status": "verified"}
            assert client.post("/auth/verify", json={"token": link.group(1)}).json() == {
                "status": "already_verified"
            }
            # Every verification link of the user is used up.
            assert (
                query(
                    name,
                    "SELECT count(*) FROM auth_tokens WHERE purpose = 'verify' AND consumed_at IS NULL",
                )[0][0]
                == 0
            )
            row = query(name, "SELECT verified_at, institution_id FROM users")[0]
            assert row["verified_at"] is not None and row["institution_id"] == institution

            me = client.get("/auth/sessions/me", headers=bearer(token))
            assert me.status_code == 200 and me.json()["verified"] is True
            assert me.json()["role"] == "student"
    finally:
        drop_database(name)


def test_an_address_outside_the_institution_domains_stays_unverified():
    name = new_database()
    try:
        query(
            name, "INSERT INTO institutions (id, name) VALUES ($1, 'ITU')", institution := uuid4()
        )
        query(
            name,
            "INSERT INTO institution_domains (domain, institution_id) VALUES ('itu.edu.tr', $1)",
            institution,
        )
        mailer = Outgoing()
        app = create_app(database_url=url(name), auth=SETTINGS, mailer=mailer)
        account = {
            "email": "can@example.com",
            "name": "Synthetic Visitor",
            "password": PASSWORD,
            "role": "student",
        }
        with TestClient(app, base_url="http://localhost:8000") as client:
            assert (
                client.post("/auth/registrations", json=account, headers=BROWSER).status_code == 201
            )
            assert client.portal.call(app.state.verification_service.deliver_due) == 1
            token = re.search(r"token=(\S+)", mailer.messages[0][2]).group(1)
            refused = client.post("/auth/verify", json={"token": token})
            assert refused.status_code == 403, refused.text
            assert refused.json()["error"]["code"] == "domain_not_allowed"
            assert query(name, "SELECT verified_at FROM users")[0]["verified_at"] is None
    finally:
        drop_database(name)


async def test_a_failed_send_waits_for_its_retry_and_then_for_an_admin_and_a_resend_adds_a_job():
    name = new_database()
    try:
        user = uuid4()
        add_user(name, user, "student")
        engine = create_engine(url(name))
        try:
            outbox = SqlOutbox(Database(engine))
            now = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
            await outbox.add(user)
            [job] = await outbox.due(now, 20)
            assert (job.user_id, job.attempts) == (user, 0)

            await outbox.failed(job.id, 1, now + timedelta(minutes=1))
            assert await outbox.due(now, 20) == []  # not before its retry time
            [again] = await outbox.due(now + timedelta(minutes=1), 20)
            assert (again.id, again.attempts) == (job.id, 1)

            await outbox.failed(job.id, 4, None)  # no retry left: an Admin decides (FR-04)
            assert await outbox.due(now + timedelta(days=1), 20) == []
            assert query(name, "SELECT state FROM verification_jobs")[0]["state"] == "manual"

            await outbox.add(user)  # a resend
            [new] = await outbox.due(now + timedelta(days=1), 20)
            await outbox.done(new.id)
            assert await outbox.due(now + timedelta(days=1), 20) == []
            assert await SqlAccounts(Database(engine)).pending_email(user) == f"{user}@demo.edu"
        finally:
            await engine.dispose()
    finally:
        drop_database(name)
