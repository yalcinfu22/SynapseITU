"""Opt-in, per-case disposable PostgreSQL databases for the outbox and in-app inbox."""

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import pytest
from app.auth.api import service_factory
from app.auth.lifecycle import DEFAULT_SESSION_POLICY, AuthService
from app.auth.recovery import PasswordRecovery
from app.auth.registration import RegistrationService
from app.auth.storage import SqlAuthRepository, SqlRegistrationRepository
from app.auth.tokens import AccessTokenConfig
from app.db import create_engine, session_factory
from app.errors import ApiError
from app.main import create_app
from app.notifications.api import create_notification_router
from app.notifications.boost_bridge import forward_paid_boost
from app.notifications.events import (
    AnswerEvent,
    InvalidNotificationEvent,
    delivery_for,
)
from app.notifications.models import DeliveryOutcome, NotificationCursor
from app.notifications.service import NotificationService
from app.notifications.storage import PostgresNotifications
from app.outbox import (
    OutboxUnavailable,
    PostgresOutbox,
    RetryBeforeSend,
    enqueue_notification,
    enqueue_reset,
    enqueue_verification,
)
from httpx import ASGITransport, AsyncClient
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.skipif(
    os.getenv("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Requires disposable loopback PostgreSQL with pgvector",
)
ROOT = Path(__file__).resolve().parents[3]
DRAFT = ROOT / "docs/database-design/drafts"
TOPIC = "board.answer_created"
USER = UUID(int=101)
OTHER = UUID(int=102)
EVENT = AnswerEvent(recipient_id=USER, reply_id=UUID(int=103))
EMAIL = "synthetic@example.test"
PASSWORD = "synthetic password"


@pytest.fixture
async def sessions():
    name = "synapseitu_test_delivery_" + uuid4().hex
    opts = dict(
        host="127.0.0.1",
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("POSTGRES_USER", "synapseitu"),
        password=os.getenv("POSTGRES_PASSWORD", "synapseitu-local"),
    )
    control = await asyncpg.connect(database="postgres", **opts)
    try:
        await control.execute(f'CREATE DATABASE "{name}" TEMPLATE template0')
        try:
            conn = await asyncpg.connect(database=name, **opts)
            try:
                for source in (
                    ROOT / "backend/migrations/001_baseline.up.sql",
                    DRAFT / "auth-sessions.up.sql",
                    DRAFT / "delivery.up.sql",
                ):
                    await conn.execute(source.read_text())
                await conn.executemany(
                    "INSERT INTO users(id,email,name,password_hash,role) VALUES ($1,$2,'Synthetic','unused','student')",
                    [(USER, "first@example.test"), (OTHER, "second@example.test")],
                )
                url = URL.create(
                    "postgresql",
                    username=opts["user"],
                    password=opts["password"],
                    host=opts["host"],
                    port=opts["port"],
                    database=name,
                )
                engine = create_engine(url.render_as_string(hide_password=False))
                try:
                    yield session_factory(engine)
                finally:
                    await engine.dispose()
                await conn.execute((DRAFT / "delivery.down.sql").read_text())
                assert await conn.fetchval("SELECT to_regclass('outbox_events') IS NULL")
            finally:
                await conn.close()
        finally:
            await control.execute(f'DROP DATABASE "{name}"')
    finally:
        await control.close()


async def sql(sessions, statement):
    async with sessions.begin() as db:
        result = await db.execute(text(statement))
        return result.scalar() if result.returns_rows else None


async def enqueue(sessions, event=EVENT):
    async with sessions.begin() as db:
        await enqueue_notification(db, TOPIC, event.model_dump_json())


async def due(sessions):
    await sql(
        sessions,
        "UPDATE outbox_events SET available_at=now()-interval '1 second' WHERE outcome IS NULL",
    )


async def register(sessions, writer=enqueue_verification):
    async with sessions() as db:
        await RegistrationService(SqlRegistrationRepository(db, writer)).register(
            name="Synthetic", email=EMAIL, password=PASSWORD, role="student"
        )


async def reset(sessions, writer=enqueue_reset, email=EMAIL):
    async with sessions() as db:
        await PasswordRecovery(SqlAuthRepository(db), b"K" * 32).request(email, writer)


async def test_concurrent_fanout_claims_and_replay(sessions):
    other = AnswerEvent(recipient_id=OTHER, reply_id=EVENT.reply_id)
    await asyncio.gather(enqueue(sessions), enqueue(sessions), enqueue(sessions, other))
    queue = PostgresOutbox(sessions)
    results = await asyncio.gather(*(queue.process_notification() for _ in range(5)))
    assert results.count(True) == 2
    await enqueue(sessions)
    assert not await queue.process_notification()
    assert (
        await sql(
            sessions,
            "SELECT count(*) FROM outbox_events WHERE outcome='created' AND payload IS NULL AND attempt_count=1",
        )
        == 2
    )
    repo = PostgresNotifications(sessions)
    assert await repo.count_unread(USER) == await repo.count_unread(OTHER) == 1
    d = delivery_for(EVENT, datetime.now(UTC))
    assert await repo.deliver_once(d, default_enabled=True) == DeliveryOutcome.DUPLICATE


async def test_producer_validation_conflicting_identity_and_rollback(sessions):
    async with sessions() as db:
        with pytest.raises(RuntimeError, match="producer transaction"):
            await enqueue_notification(db, TOPIC, EVENT.model_dump_json())
        with pytest.raises(InvalidNotificationEvent):
            async with db.begin():
                await enqueue_notification(db, TOPIC, json.dumps({"password": "private"}))
        report = dict(report_id=str(uuid4()), recipient_id=str(USER), outcome="post_hidden")
        with pytest.raises(ValueError, match="Conflicting payload"):
            async with db.begin():
                await enqueue_notification(db, "moderation.outcome", json.dumps(report))
                await enqueue_notification(
                    db, "moderation.outcome", json.dumps(report | {"outcome": "user_warned"})
                )
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 0


async def test_claim_recovery_and_fencing(sessions):
    await enqueue(sessions)
    queue = PostgresOutbox(sessions)
    old = await queue.claim([TOPIC])
    assert old and not await queue.process_notification()
    await due(sessions)
    assert await queue.process_notification()
    await queue._retry(old)
    assert (
        await sql(sessions, "SELECT attempt_count FROM outbox_events WHERE outcome='created'") == 2
    )


async def test_final_abandoned_attempt_exhausted(sessions):
    await enqueue(sessions)
    queue = PostgresOutbox(sessions)
    for _ in range(4):
        assert await queue.claim([TOPIC])
        await due(sessions)
    assert not await queue.process_notification()
    assert (
        await sql(
            sessions,
            "SELECT attempt_count FROM outbox_events WHERE outcome='exhausted' AND payload IS NULL",
        )
        == 4
    )


@pytest.mark.parametrize("suppression", ["disabled", "recipient_unavailable"])
async def test_terminal_receipt_survives_preference_or_account_change(sessions, suppression):
    repo = PostgresNotifications(sessions)
    await enqueue(sessions)
    if suppression == "disabled":
        assert await repo.save_preference(USER, "answers", False)
    else:
        await sql(sessions, f"UPDATE users SET suspended_at=now() WHERE id='{USER}'")
    assert await PostgresOutbox(sessions).process_notification()
    await sql(sessions, "UPDATE users SET suspended_at=NULL")
    assert await repo.save_preference(USER, "answers", True)
    assert (
        await repo.deliver_once(delivery_for(EVENT, datetime.now(UTC)), default_enabled=True)
    ).value == suppression
    assert await repo.count_unread(USER) == 0
    assert await sql(sessions, "SELECT outcome FROM outbox_events") == suppression


async def test_recipient_erasure_scrubs_claim_and_cascades(sessions):
    queue, repo = PostgresOutbox(sessions), PostgresNotifications(sessions)
    await enqueue(sessions)
    await queue.process_notification()
    await repo.save_preference(USER, "answers", True)
    pending = AnswerEvent(recipient_id=USER, reply_id=uuid4())
    await enqueue(sessions, pending)
    assert await queue.claim([TOPIC])
    await sql(sessions, f"DELETE FROM users WHERE id='{USER}'")
    await enqueue(sessions, pending)
    await enqueue(sessions, AnswerEvent(recipient_id=USER, reply_id=uuid4()))
    assert not await queue.process_notification()
    assert (
        await sql(
            sessions,
            "SELECT count(*) FROM outbox_events WHERE outcome='recipient_unavailable' AND payload IS NULL AND subject_id IS NULL",
        )
        == 2
    )
    for table in ("notification_receipts", "notifications", "notification_preferences"):
        assert await sql(sessions, f"SELECT count(*) FROM {table}") == 0


async def test_notification_failure_rolls_back_receipt_and_ack(sessions):
    await enqueue(sessions)
    queue = PostgresOutbox(sessions)
    await sql(sessions, "ALTER TABLE notifications ADD CONSTRAINT reject_test CHECK (false)")
    with pytest.raises(
        OutboxUnavailable, match="Delivery storage is temporarily unavailable"
    ) as failure:
        await queue.process_notification()
    assert failure.value.__context__ is None
    assert await sql(sessions, "SELECT count(*) FROM notification_receipts") == 0
    assert (
        await sql(
            sessions, "SELECT count(*) FROM outbox_events WHERE outcome IS NULL AND attempt_count=1"
        )
        == 1
    )
    await sql(sessions, "ALTER TABLE notifications DROP CONSTRAINT reject_test")
    await due(sessions)
    assert await queue.process_notification()


async def test_concurrent_direct_delivery_and_tied_cursor(sessions):
    repo = PostgresNotifications(sessions)
    now = datetime.now(UTC)
    d = delivery_for(EVENT, now)
    outcomes = await asyncio.gather(*(repo.deliver_once(d, default_enabled=True) for _ in range(4)))
    assert (
        outcomes.count(DeliveryOutcome.CREATED) == 1
        and outcomes.count(DeliveryOutcome.DUPLICATE) == 3
    )
    for _ in range(3):
        await repo.deliver_once(
            delivery_for(AnswerEvent(recipient_id=USER, reply_id=uuid4()), now),
            default_enabled=True,
        )
    first = await repo.list_inbox(USER, 2, None)
    second = await repo.list_inbox(USER, 2, NotificationCursor(first[-1].created_at, first[-1].id))
    ids = [n.id for n in (*first, *second)]
    assert len(set(ids)) == 4 and ids == sorted(ids, reverse=True)
    assert await repo.mark_read(OTHER, ids[0], now) is None
    item = await repo.mark_read(USER, ids[0], now)
    assert item == await repo.mark_read(USER, ids[0], datetime.now(UTC))
    assert await repo.count_unread(USER) == 3


async def test_auth_intents_commit_delivery_and_privacy(sessions):
    await register(sessions)
    await reset(sessions)
    await reset(sessions, email="missing@example.test")
    queue = PostgresOutbox(sessions)

    async def verify(key, intent):
        assert key and intent.user_id == await sql(
            sessions, "SELECT id FROM users WHERE email='synthetic@example.test'"
        )
        # Independent transaction obtains the queue row lock while the handler is running.
        async with sessions.begin() as db:
            await db.execute(
                text("SELECT event_key FROM outbox_events WHERE event_key=:key FOR UPDATE NOWAIT"),
                {"key": key},
            )

    assert await queue.process_verification(verify)
    resolved = []

    async def recover(key, intent):
        async with sessions() as db:
            delivery = await PasswordRecovery(SqlAuthRepository(db), b"K" * 32).prepare_delivery(
                intent
            )
        if delivery:
            assert delivery.email == EMAIL
            stored = await sql(sessions, "SELECT string_agg(payload::text,' ') FROM outbox_events")
            assert all(secret not in stored for secret in [EMAIL, PASSWORD, delivery.token])
        resolved.append(bool(delivery))

    assert await queue.process_reset(recover)
    assert await queue.process_reset(recover)
    assert sorted(resolved) == [False, True]
    assert (
        await sql(
            sessions,
            "SELECT count(*) FROM outbox_events WHERE outcome='handled' AND payload IS NULL",
        )
        == 3
    )


async def test_auth_enqueue_failure_rolls_back_account_or_token(sessions):
    async def fail_verify(db, intent):
        await enqueue_verification(db, intent)
        await db.execute(text("SELECT 1/0"))

    async def fail_reset(db, intent):
        await enqueue_reset(db, intent)
        await db.execute(text("SELECT 1/0"))

    with pytest.raises(ApiError) as err:
        await register(sessions, fail_verify)
    assert err.value.status == 503 and await sql(sessions, "SELECT count(*) FROM users") == 2
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 0
    await register(sessions)
    with pytest.raises(ApiError) as err:
        await reset(sessions, fail_reset)
    assert err.value.status == 503 and await sql(sessions, "SELECT count(*) FROM auth_tokens") == 0
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 1


async def test_bounded_mail_retries_and_uncertain_ack(sessions):
    await register(sessions)
    await reset(sessions)
    queue = PostgresOutbox(sessions)
    attempts = []

    async def before(key, intent):
        attempts.append(key)
        raise RetryBeforeSend("synthetic private failure")

    for _ in range(4):
        assert await queue.process_verification(before)
        await due(sessions)
    assert not await queue.process_verification(before) and len(set(attempts)) == 1
    assert (
        await sql(sessions, "SELECT attempt_count FROM outbox_events WHERE outcome='exhausted'")
        == 4
    )

    async def uncertain(key, intent):
        raise TimeoutError("synthetic address")

    assert await queue.process_reset(uncertain)
    assert not await queue.process_reset(uncertain)
    assert (
        await sql(
            sessions,
            "SELECT attempt_count FROM outbox_events WHERE outcome='delivery_uncertain' AND payload IS NULL",
        )
        == 1
    )


async def test_interrupted_mail_dispatch_is_quarantined(sessions):
    await register(sessions)
    queue = PostgresOutbox(sessions)

    async def interrupt(key, intent):
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await queue.process_verification(interrupt)
    await due(sessions)
    assert not await queue.process_verification(interrupt)
    assert await sql(sessions, "SELECT outcome FROM outbox_events") == "delivery_uncertain"


async def test_inbox_http_ownership_and_preferences(sessions):
    config = AccessTokenConfig(b"T" * 32, "test", "inbox")
    await register(sessions)
    async with sessions() as db:
        token = await AuthService(SqlAuthRepository(db), config).login(EMAIL, PASSWORD)
    uid = await sql(sessions, "SELECT id FROM users WHERE email='synthetic@example.test'")
    repo = PostgresNotifications(sessions)
    own = delivery_for(AnswerEvent(recipient_id=uid, reply_id=uuid4()), datetime.now(UTC))
    foreign = delivery_for(EVENT, datetime.now(UTC))
    for d in (own, foreign):
        await repo.deliver_once(d, default_enabled=True)
    app = create_app()
    assert not any(path.startswith("/notifications") for path in app.openapi()["paths"])
    app.state.auth_service_factory = service_factory(sessions, config, DEFAULT_SESSION_POLICY)
    app.include_router(create_notification_router(NotificationService(repo)))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/notifications")).status_code == 401
        client.headers["Authorization"] = f"Bearer {token.access_token}"
        inbox = await client.get("/notifications")
        assert inbox.headers["cache-control"] == "no-store"
        assert [r["id"] for r in inbox.json()["items"]] == [str(own.notification.id)]
        assert (
            await client.put(f"/notifications/{foreign.notification.id}/read")
        ).status_code == 404
        assert await repo.count_unread(USER) == 1
        assert (await client.get("/notifications?after_id=" + str(uuid4()))).status_code == 422
        assert (await client.put(f"/notifications/{own.notification.id}/read")).status_code == 200
        assert (await client.get("/notifications/unread-count")).json() == {"count": 0}
        assert (
            await client.put("/notifications/preferences/answers", json={"enabled": "false"})
        ).status_code == 422
        assert (
            await client.put("/notifications/preferences/answers", json={"enabled": False})
        ).status_code == 200
        prefs = (await client.get("/notifications/preferences")).json()
        assert {"category": "answers", "enabled": False} in prefs["items"]
        await sql(sessions, f"UPDATE users SET suspended_at=now() WHERE id='{uid}'")
        assert (await client.get("/notifications")).status_code in (401, 403)


async def test_delivery_waits_for_inflight_preference_commit(sessions, monkeypatch):
    await enqueue(sessions)
    uid = EVENT.recipient_id
    async with sessions.begin() as db:
        await db.execute(text("SELECT id FROM users WHERE id=:id FOR UPDATE"), {"id": uid})
        await db.execute(
            text("INSERT INTO notification_preferences VALUES (:id,'answers',false)"), {"id": uid}
        )
        queue = PostgresOutbox(sessions)
        claim = queue.claim
        claimed = asyncio.Event()

        async def signal_after_claim(topics):
            ticket = await claim(topics)
            claimed.set()
            return ticket

        monkeypatch.setattr(queue, "claim", signal_after_claim)
        task = asyncio.create_task(queue.process_notification())
        await asyncio.wait_for(claimed.wait(), 10)
        assert not task.done()
    assert await asyncio.wait_for(task, 10)
    assert await sql(sessions, "SELECT outcome FROM outbox_events") == "disabled"
    assert await PostgresNotifications(sessions).count_unread(uid) == 0


async def test_invalid_stored_body_is_quarantined(sessions):
    await enqueue(sessions)
    await sql(sessions, """UPDATE outbox_events SET payload='{"unknown":"synthetic"}'::jsonb""")
    assert await PostgresOutbox(sessions).process_notification()
    assert (
        await sql(
            sessions,
            "SELECT count(*) FROM outbox_events WHERE outcome='invalid_payload' AND payload IS NULL",
        )
        == 1
    )
    assert await sql(sessions, "SELECT count(*) FROM notification_receipts") == 0


async def test_real_credit_settlements_and_replay(sessions):
    credits = pytest.importorskip(
        "app.credits.service", reason="Requires the reviewed #88 payout field and SQL drafts"
    )
    migrations = Path(credits.__file__).parents[2] / "migrations"
    async with sessions() as db:
        url = db.get_bind().url.set(drivername="postgresql")
    conn = await asyncpg.connect(url.render_as_string(hide_password=False))
    try:
        for name in ("credit_allowance.up.sql", "credit_ledger.up.sql"):
            await conn.execute((migrations / name).read_text())
        policy = credits.CreditSettings()
        producer = credits.PostgresCredits(pool=None, policy_reader=None)
        async with conn.transaction():
            await producer.reward_profile(conn, policy=policy, user_id=USER)
        for boosted in (False, True):
            question = uuid4()
            answer = credits.Answer(uuid4(), OTHER, datetime.now(UTC))
            if boosted:
                async with conn.transaction():
                    await producer.boost_question(
                        conn,
                        policy=policy,
                        question_id=question,
                        asker_id=USER,
                        actor_id=USER,
                        request_id=uuid4(),
                        amount=5,
                    )
            async with conn.transaction():
                await producer.settle_question(
                    conn,
                    policy=policy,
                    question_id=question,
                    asker_id=USER,
                    actor_id=USER,
                    answers=[answer],
                    accepted=answer,
                )
            row = await conn.fetchrow(
                "SELECT * FROM credit_notification_outbox WHERE question_id=$1", question
            )
            assert row["amount"] == (10 if boosted else 5)
            assert row["boost_payout_amount"] == (5 if boosted else 0)
            if boosted:
                # Simulate a source acknowledgement that updates no row.
                await conn.execute("""
                    CREATE FUNCTION suppress_test_credit_ack() RETURNS trigger
                    LANGUAGE plpgsql AS $$ BEGIN RETURN NULL; END; $$;
                    CREATE TRIGGER suppress_test_credit_ack BEFORE UPDATE
                    ON credit_notification_outbox FOR EACH ROW EXECUTE FUNCTION suppress_test_credit_ack();
                """)
                try:
                    with pytest.raises(RuntimeError, match="Could not acknowledge"):
                        await forward_paid_boost(sessions)
                    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 0
                    assert not await conn.fetchval(
                        "SELECT delivered_at IS NOT NULL FROM credit_notification_outbox WHERE question_id=$1",
                        question,
                    )
                finally:
                    await conn.execute(
                        "DROP TRIGGER suppress_test_credit_ack ON credit_notification_outbox"
                    )
                    await conn.execute("DROP FUNCTION suppress_test_credit_ack()")
            assert await forward_paid_boost(sessions)
            assert not await forward_paid_boost(sessions)
            acknowledged = await conn.fetchval(
                "SELECT delivered_at IS NOT NULL FROM credit_notification_outbox WHERE question_id=$1",
                question,
            )
            assert acknowledged is True
            if not boosted:
                assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 0
                continue
            # Simulate an operator re-driving the paid source row after handoff.
            await conn.execute(
                "UPDATE credit_notification_outbox SET delivered_at=NULL WHERE question_id=$1",
                question,
            )
            assert await forward_paid_boost(sessions)
            assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 1
            queue = PostgresOutbox(sessions)
            assert await queue.process_notification()
            assert not await queue.process_notification()
            assert (
                await sql(sessions, "SELECT event_key FROM notification_receipts")
                == row["event_key"]
            )
        assert await PostgresNotifications(sessions).count_unread(OTHER) == 1
    finally:
        await conn.close()


@pytest.fixture
async def credit_world(sessions):
    """The pinned #115 credit schema and implementation on the same disposable database."""
    credits = pytest.importorskip("app.credits.service", reason="Requires the pinned credits tree")
    migrations = Path(credits.__file__).parents[2] / "migrations"
    async with sessions() as db:
        url = db.get_bind().url.set(drivername="postgresql")
    conn = await asyncpg.connect(url.render_as_string(hide_password=False))
    try:
        for name in ("credit_allowance.up.sql", "credit_ledger.up.sql"):
            await conn.execute((migrations / name).read_text())
        policy = credits.CreditSettings()
        producer = credits.PostgresCredits(pool=None, policy_reader=None)
        async with conn.transaction():
            await producer.reward_profile(conn, policy=policy, user_id=USER)

        async def settle(boosted: bool) -> UUID:
            question = uuid4()
            answer = credits.Answer(uuid4(), OTHER, datetime.now(UTC))
            if boosted:
                async with conn.transaction():
                    await producer.boost_question(
                        conn,
                        policy=policy,
                        question_id=question,
                        asker_id=USER,
                        actor_id=USER,
                        request_id=uuid4(),
                        amount=5,
                    )
            async with conn.transaction():
                await producer.settle_question(
                    conn,
                    policy=policy,
                    question_id=question,
                    asker_id=USER,
                    actor_id=USER,
                    answers=[answer],
                    accepted=answer,
                )
            return question

        async def delivered(question: UUID) -> bool:
            return await conn.fetchval(
                "SELECT delivered_at IS NOT NULL FROM credit_notification_outbox WHERE question_id=$1",
                question,
            )

        yield settle, delivered
    finally:
        await conn.close()


async def test_reward_only_settlement_is_acknowledged_without_notification(sessions, credit_world):
    settle, delivered = credit_world
    question = await settle(False)
    assert not await delivered(question)
    assert await forward_paid_boost(sessions)
    assert await delivered(question)
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 0
    assert await PostgresNotifications(sessions).count_unread(OTHER) == 0
    assert not await forward_paid_boost(sessions)


async def test_paid_boost_respects_disabled_question_boost_preference(sessions, credit_world):
    settle, delivered = credit_world
    assert await PostgresNotifications(sessions).save_preference(OTHER, "question_boosts", False)
    question = await settle(True)
    assert await forward_paid_boost(sessions)
    assert await delivered(question)  # the handoff itself is not blocked by the preference
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 1
    assert await PostgresOutbox(sessions).process_notification()
    assert await sql(sessions, "SELECT outcome FROM outbox_events") == "disabled"
    assert await PostgresNotifications(sessions).count_unread(OTHER) == 0


async def test_user_lock_conflict_rolls_back_the_handoff_and_a_retry_succeeds(
    sessions, credit_world
):
    settle, delivered = credit_world
    question = await settle(True)
    async with sessions.begin() as holder:
        # Erasure-style holder of the recipient row.
        await holder.execute(text("SELECT id FROM users WHERE id=:id FOR UPDATE"), {"id": OTHER})
        with pytest.raises(DBAPIError) as raised:
            await forward_paid_boost(sessions)
        cause = raised.value.orig
        codes = {
            getattr(cause, "sqlstate", None),
            getattr(cause, "pgcode", None),
            getattr(cause.__cause__, "sqlstate", None),
        }
        assert "55P03" in codes
    assert not await delivered(question)
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 0
    assert await forward_paid_boost(sessions)
    assert await delivered(question)
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 1


async def test_concurrent_forwarders_hand_off_a_paid_boost_once(sessions, credit_world):
    settle, delivered = credit_world
    question = await settle(True)
    results = await asyncio.gather(forward_paid_boost(sessions), forward_paid_boost(sessions))
    assert results.count(True) == 1
    assert await delivered(question)
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 1
    queue = PostgresOutbox(sessions)
    assert await queue.process_notification()
    assert not await queue.process_notification()
    assert await PostgresNotifications(sessions).count_unread(OTHER) == 1
