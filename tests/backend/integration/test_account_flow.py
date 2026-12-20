"""Register, verify by the mailed link and log in, on PostgreSQL through the application
(WBS-1.1, WBS-1.2; Search Path).

The real routes, services, repositories and tables. Only the SMTP transport is replaced by a
mailer that keeps the messages (the SMTP adapter has its own tests).

    docker compose up -d --wait db
    cd backend
    SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest
"""

import asyncio
import re
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from postgres import add_user, alembic, drop_database, new_database, query, requires_postgres, url

from app.auth.runtime import AuthSettings
from app.db import Database, create_engine, session_factory
from app.main import create_app
from app.verification.db_store import SqlAccounts, SqlOutbox, SqlVerificationTokens
from app.verification.ports import TokenCheck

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
            jobs = query(
                name,
                "SELECT count(*) FROM outbox_events WHERE topic = 'auth.verification_requested'",
            )
            assert jobs[0][0] == 1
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


async def test_shared_queue_retries_then_exhausts_and_accepts_resend():
    name = new_database()
    try:
        user = uuid4()
        add_user(name, user, "student")
        engine = create_engine(url(name))
        try:
            outbox = SqlOutbox(session_factory(engine))
            now = datetime.now(UTC)
            await outbox.add(user)
            event_key = None
            for attempt in range(4):
                [job] = await outbox.due(now, 20)
                assert (job.user_id, job.attempts) == (user, attempt)
                key = job.id.split(":")[0]
                assert event_key in (None, key)
                event_key = key
                assert await outbox.begin_dispatch(job.id)
                retry = now + timedelta(minutes=1) if attempt < 3 else None
                await outbox.failed(job.id, attempt + 1, retry)
                assert await outbox.due(now, 20) == []
                if retry is not None:
                    query(
                        name, "UPDATE outbox_events SET available_at=now() WHERE event_key=$1", key
                    )
            row = query(name, "SELECT outcome,payload,claim_id FROM outbox_events")[0]
            assert row["outcome"] == "exhausted" and row["payload"] is None
            assert row["claim_id"] is None
            await outbox.add(user)
            [new] = await outbox.due(now, 20)
            assert new.id.split(":")[0] != event_key
            await outbox.done(new.id)
            assert await outbox.due(now, 20) == []
            assert await SqlAccounts(Database(engine)).pending_email(user) == f"{user}@demo.edu"
        finally:
            await engine.dispose()
    finally:
        drop_database(name)


async def test_concurrent_queue_claims_and_expired_dispatch_are_fenced():
    name = new_database()
    try:
        user = uuid4()
        add_user(name, user, "student")
        engine = create_engine(url(name))
        try:
            a = SqlOutbox(session_factory(engine))
            b = SqlOutbox(session_factory(engine))
            now = datetime.now(UTC)
            await a.add(user)
            left, right = await asyncio.gather(a.due(now, 1), b.due(now, 1))
            assert len(left) + len(right) == 1
            stale = (left + right)[0]
            key = stale.id.split(":")[0]
            query(name, "UPDATE outbox_events SET available_at=now() WHERE event_key=$1", key)
            [fresh] = await b.due(now, 1)
            assert fresh.id != stale.id
            assert not await a.begin_dispatch(stale.id)
            assert await b.begin_dispatch(fresh.id)
            await a.done(stale.id)
            # An admitted but abandoned send must become terminal, not be replayed.
            query(name, "UPDATE outbox_events SET available_at=now() WHERE event_key=$1", key)
            assert await a.due(now, 1) == []
            row = query(name, "SELECT outcome,payload,claim_id FROM outbox_events")[0]
            assert row["outcome"] == "delivery_uncertain"
            assert row["payload"] is None and row["claim_id"] is None
        finally:
            await engine.dispose()
    finally:
        drop_database(name)


async def test_concurrent_distinct_verification_tokens_serialize_by_user():
    name = new_database()
    try:
        user, institution = uuid4(), uuid4()
        add_user(name, user, "student")
        query(name, "INSERT INTO institutions (id,name) VALUES ($1,'Demo')", institution)
        query(
            name,
            "INSERT INTO institution_domains (domain,institution_id) VALUES ('demo.edu',$1)",
            institution,
        )
        engine = create_engine(url(name))
        try:
            first = SqlVerificationTokens(Database(engine))
            second = SqlVerificationTokens(Database(engine))
            now = datetime.now(UTC)
            for digest in ("a" * 64, "b" * 64):
                assert await first.save(user, digest, now, now + timedelta(days=1))
            results = await asyncio.wait_for(
                asyncio.gather(
                    first.verify("a" * 64, now, lambda _: True),
                    second.verify("b" * 64, now, lambda _: True),
                ),
                timeout=10,
            )
            assert set(results) == {TokenCheck.VERIFIED, TokenCheck.ALREADY_VERIFIED}
            assert not await first.save(user, "c" * 64, now, now + timedelta(days=1))
            unconsumed = query(name, "SELECT count(*) FROM auth_tokens WHERE consumed_at IS NULL")
            assert unconsumed[0][0] == 0
            assigned = query(name, "SELECT institution_id FROM users WHERE id=$1", user)
            assert assigned[0][0] == institution
        finally:
            await engine.dispose()
    finally:
        drop_database(name)


def test_agreed_delivery_and_auth_migrations_upgrade_downgrade_reupgrade():
    name = new_database("009")
    try:
        for _ in range(2):
            alembic(name, "upgrade", "012")
            assert query(name, "SELECT version_num FROM alembic_version")[0][0] == "012"
            for table in ("credit_accounts", "outbox_events", "auth_tokens"):
                assert query(name, "SELECT to_regclass($1)::text", table)[0][0] == table
            alembic(name, "downgrade", "009")
            assert query(name, "SELECT to_regclass('outbox_events')")[0][0] is None
            for table in ("credit_accounts", "auth_tokens", "verification_jobs"):
                assert query(name, "SELECT to_regclass($1)::text", table)[0][0] == table
    finally:
        drop_database(name)


def test_cutover_refuses_open_legacy_jobs():
    name = new_database("009")
    try:
        user = uuid4()
        add_user(name, user, "student")
        query(name, "INSERT INTO verification_jobs (id, user_id) VALUES ($1,$2)", uuid4(), user)
        with pytest.raises(AssertionError, match="Drain legacy verification jobs"):
            alembic(name, "upgrade", "012")
        query(name, "UPDATE verification_jobs SET state='done'")
        alembic(name, "upgrade", "012")
    finally:
        drop_database(name)


@pytest.mark.parametrize("scenario", ["approve", "deny", "audit-rollback", "race", "delete"])
def test_exhausted_delivery_creates_audited_manual_verification_request(scenario):
    from app.auth.passwords import hash_password
    from app.auth.tokens import digest_opaque_token, generate_opaque_token
    from app.mailer import MailNotSubmittedError

    class OfflineMailer(Outgoing):
        offline = True

        async def send(self, to, subject, text):
            if self.offline:
                raise MailNotSubmittedError("synthetic mail outage")
            await super().send(to, subject, text)

    name = new_database()
    try:
        institution = uuid4()
        query(name, "INSERT INTO institutions (id,name) VALUES ($1,'ITU')", institution)
        query(
            name,
            "INSERT INTO institution_domains (domain,institution_id) VALUES ('itu.edu.tr',$1)",
            institution,
        )
        admin_id = uuid4()
        query(
            name,
            "INSERT INTO users (id,email,name,password_hash,role,verified_at) VALUES ($1,'admin@itu.edu.tr','Admin',$2,'admin',now())",
            admin_id,
            hash_password(PASSWORD),
        )
        mailer = OfflineMailer()
        app = create_app(database_url=url(name), auth=SETTINGS, mailer=mailer)
        with TestClient(app, base_url="http://localhost:8000") as client:
            assert (
                client.post(
                    "/auth/registrations",
                    headers=BROWSER,
                    json={
                        "email": "manual@itu.edu.tr",
                        "name": "Manual student",
                        "password": PASSWORD,
                        "role": "student",
                    },
                ).status_code
                == 201
            )
            student_id = query(name, "SELECT id FROM users WHERE email='manual@itu.edu.tr'")[0][0]

            def login(email):
                client.cookies.clear()
                response = client.post(
                    "/auth/sessions", headers=BROWSER, json={"email": email, "password": PASSWORD}
                )
                assert response.status_code == 201, response.text
                return bearer(response.json()["access_token"])

            student = login("manual@itu.edu.tr")
            admin = login("admin@itu.edu.tr")
            path = "/admin/verification-requests"
            assert client.get(path, headers=student).status_code == 403
            for attempt in range(4):
                query(name, "UPDATE outbox_events SET available_at=now() WHERE outcome IS NULL")
                assert client.portal.call(app.state.verification_service.deliver_due) == 0
                items = client.get(path, headers=admin).json()["items"]
                assert len(items) == (1 if attempt == 3 else 0)
            request = items[0]
            assert request["user_id"] == str(student_id)
            row = query(name, "SELECT subject_id,payload,outcome FROM outbox_events")[0]
            assert (
                row["subject_id"] == student_id
                and row["payload"] is None
                and row["outcome"] == "exhausted"
            )
            decision_path = path + "/" + request["request_id"]
            approved = scenario != "deny"
            body = {"approved": approved, "confirmed": True, "identity_checked": approved}
            assert client.patch(decision_path, headers=student, json=body).status_code == 403
            assert client.get("/auth/sessions/me", headers=student).json()["verified"] is False
            if scenario == "delete":
                # #179 is not mounted; exercise the actual migrated subject FK and stale decision.
                query(name, "DELETE FROM users WHERE id=$1", student_id)
                assert client.get(path, headers=admin).json() == {"items": []}
                assert client.patch(decision_path, headers=admin, json=body).status_code == 409
                assert tuple(
                    query(name, "SELECT subject_id,payload,outcome FROM outbox_events")[0]
                ) == (None, None, "exhausted")
                assert (
                    query(name, "SELECT count(*) FROM auth_tokens WHERE user_id=$1", student_id)[0][
                        0
                    ]
                    == 0
                )
                assert query(name, "SELECT count(*) FROM admin_audit_events")[0][0] == 0
                return

            if scenario == "race":
                # A still-valid normal link may coexist with a failed resend. Seed its digest
                # without delivering or storing the raw credential.
                token = generate_opaque_token()
                query(
                    name,
                    "INSERT INTO auth_tokens(digest,user_id,purpose,issued_at,expires_at) "
                    "VALUES($1,$2,'verify',now(),now()+interval '1 day')",
                    digest_opaque_token(token),
                    student_id,
                )

                async def concurrent_decisions():
                    async with httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app),
                        base_url="http://localhost:8000",
                    ) as api:
                        return await asyncio.wait_for(
                            asyncio.gather(
                                api.post("/auth/verify", json={"token": token}),
                                api.patch(decision_path, headers=admin, json=body),
                            ),
                            timeout=10,
                        )

                normal, manual = client.portal.call(concurrent_decisions)
                assert normal.status_code == 200, normal.text
                if manual.status_code == 200:
                    assert normal.json()["status"] == "already_verified"
                    expected_audits = 1
                else:
                    assert manual.status_code == 409, manual.text
                    assert manual.json()["error"]["code"] == "verification_request_closed"
                    assert normal.json()["status"] == "verified"
                    expected_audits = 0
                assert (
                    query(name, "SELECT count(*) FROM admin_audit_events")[0][0] == expected_audits
                )
                assert client.get(path, headers=admin).json() == {"items": []}
                assert client.get("/auth/sessions/me", headers=student).json()["verified"] is True
                assert query(name, "SELECT subject_id FROM outbox_events")[0][0] is None
                assert (
                    query(
                        name,
                        "SELECT count(*) FROM auth_tokens WHERE user_id=$1 AND purpose='verify' "
                        "AND consumed_at IS NULL",
                        student_id,
                    )[0][0]
                    == 0
                )
                return

            if scenario == "audit-rollback":
                # Force a real database audit INSERT failure after the account/token/outbox writes.
                query(
                    name,
                    "ALTER TABLE admin_audit_events ADD CONSTRAINT test_reject_verification "
                    "CHECK (action <> 'verification.approve')",
                )
                before_tokens = query(
                    name,
                    "SELECT digest,consumed_at FROM auth_tokens WHERE user_id=$1 ORDER BY digest",
                    student_id,
                )
                refused = client.patch(decision_path, headers=admin, json=body)
                assert refused.status_code == 503, refused.text
                assert refused.json()["error"]["code"] == "admin_store_unavailable"
                assert tuple(
                    query(
                        name, "SELECT verified_at,institution_id FROM users WHERE id=$1", student_id
                    )[0]
                ) == (None, None)
                assert (
                    query(
                        name,
                        "SELECT digest,consumed_at FROM auth_tokens WHERE user_id=$1 ORDER BY digest",
                        student_id,
                    )
                    == before_tokens
                )
                assert client.get(path, headers=admin).json()["items"] == items
                assert query(name, "SELECT count(*) FROM admin_audit_events")[0][0] == 0
                query(
                    name, "ALTER TABLE admin_audit_events DROP CONSTRAINT test_reject_verification"
                )
                # The same pending request remains safely retryable after the rollback.

            result = client.patch(decision_path, headers=admin, json=body)
            assert result.status_code == 200, result.text
            assert client.get("/auth/sessions/me", headers=student).json()["verified"] is approved
            assert client.get(path, headers=admin).json() == {"items": []}
            assert client.patch(decision_path, headers=admin, json=body).status_code == 409
            audit = query(
                name,
                "SELECT admin_id,target_ref,action FROM admin_audit_events WHERE target_ref=$1",
                str(student_id),
            )
            assert len(audit) == 1
            assert audit[0]["admin_id"] == admin_id and audit[0]["action"] == (
                "verification.approve" if approved else "verification.deny"
            )
            assert query(name, "SELECT subject_id FROM outbox_events")[0][0] is None
            if approved:
                assert (
                    query(name, "SELECT institution_id FROM users WHERE id=$1", student_id)[0][0]
                    == institution
                )
                assert (
                    query(
                        name,
                        "SELECT count(*) FROM auth_tokens WHERE user_id=$1 AND purpose='verify' AND consumed_at IS NULL",
                        student_id,
                    )[0][0]
                    == 0
                )
            else:
                # Denial is not suspension: after the cooldown and SMTP recovery the student
                # may prove their address by the ordinary authenticated resend flow.
                query(
                    name,
                    "UPDATE auth_tokens SET issued_at=now()-interval '2 minutes' "
                    "WHERE user_id=$1 AND purpose='verify'",
                    student_id,
                )
                mailer.offline = False
                resent = client.post("/auth/verification/resend", headers=student)
                assert resent.status_code == 202, resent.text
                assert client.portal.call(app.state.verification_service.deliver_due) == 1
                [(to, _, message)] = mailer.messages
                assert to == "manual@itu.edu.tr"
                link = re.search(r"/verify\?token=(\S+)", message)
                assert link
                assert client.post("/auth/verify", json={"token": link.group(1)}).json() == {
                    "status": "verified"
                }
                assert client.get(path, headers=admin).json() == {"items": []}
    finally:
        drop_database(name)
