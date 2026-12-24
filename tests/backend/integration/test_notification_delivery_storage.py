"""PostgreSQL coverage adapted from the original delivery stack."""

import asyncio
import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import asyncpg
import pytest
from httpx import ASGITransport, AsyncClient
from postgres import alembic, drop_database, new_database, query, requires_postgres, url
from sqlalchemy import text
from test_admin_runtime import ORIGIN, account, login
from test_application_storage import published

from app import delivery_worker
from app.applications.service import NoApplicationEvents
from app.auth.browser import CookieTransport
from app.auth.current_user import CurrentUser
from app.auth.runtime import AuthSettings
from app.auth.tokens import AccessTokenConfig
from app.boards.schemas import ReplyCreate, ThreadCreate
from app.credits.board_events import BoardCreditEvents
from app.db import create_engine, session_factory
from app.main import create_app
from app.notifications.events import (
    AnswerEvent,
    ApplicationStatusEvent,
    InvalidNotificationEvent,
    delivery_for,
)
from app.notifications.models import DeliveryOutcome, NotificationCursor
from app.notifications.producers import InterestNotifications
from app.notifications.storage import PostgresNotifications
from app.outbox import OutboxUnavailable, PostgresOutbox, enqueue_notification

pytestmark = requires_postgres
TOPIC = "board.answer_created"
USER = UUID(int=101)
OTHER = UUID(int=102)
EVENT = AnswerEvent(recipient_id=USER, reply_id=UUID(int=103))


@pytest.fixture
async def delivery_database():
    name = new_database()
    try:
        conn = await asyncpg.connect(url(name))
        try:
            await conn.executemany(
                "INSERT INTO users(id,email,name,password_hash,role) VALUES ($1,$2,'Synthetic','unused','student')",
                [(USER, "first@example.test"), (OTHER, "second@example.test")],
            )
            yield name
        finally:
            await conn.close()
    finally:
        drop_database(name)


@pytest.fixture
async def sessions(delivery_database):
    engine = create_engine(url(delivery_database))
    try:
        yield session_factory(engine)
    finally:
        await engine.dispose()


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


async def test_concurrent_fanout_claims_and_replay(sessions):
    other = AnswerEvent(recipient_id=OTHER, reply_id=EVENT.reply_id)
    await asyncio.gather(enqueue(sessions), enqueue(sessions), enqueue(sessions, other))
    queue = PostgresOutbox(sessions)
    results = await asyncio.gather(*(queue.process_notification((TOPIC,)) for _ in range(5)))
    assert results.count(True) == 2
    await enqueue(sessions)
    assert not await queue.process_notification((TOPIC,))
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
        topic = "application.status_changed"
        body = ApplicationStatusEvent(
            recipient_id=USER, application_id=uuid4(), transition_id=uuid4()
        )
        with pytest.raises(ValueError, match="Conflicting payload"):
            async with db.begin():
                await enqueue_notification(db, topic, body.model_dump_json())
                changed = body.model_copy(update={"application_id": uuid4()})
                await enqueue_notification(db, topic, changed.model_dump_json())
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 0


async def test_claim_recovery_and_fencing(sessions):
    await enqueue(sessions)
    queue = PostgresOutbox(sessions)
    old = await queue.claim([TOPIC])
    assert old and not await queue.process_notification((TOPIC,))
    await due(sessions)
    assert await queue.process_notification((TOPIC,))
    async with sessions.begin() as db:
        assert not await queue._owned(db, old)
    assert (
        await sql(sessions, "SELECT attempt_count FROM outbox_events WHERE outcome='created'") == 2
    )


async def test_final_abandoned_attempt_exhausted(sessions):
    await enqueue(sessions)
    queue = PostgresOutbox(sessions)
    for _ in range(4):
        assert await queue.claim([TOPIC])
        await due(sessions)
    assert not await queue.process_notification((TOPIC,))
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
    assert await PostgresOutbox(sessions).process_notification((TOPIC,))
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
    await queue.process_notification((TOPIC,))
    await repo.save_preference(USER, "answers", True)
    pending = AnswerEvent(recipient_id=USER, reply_id=uuid4())
    await enqueue(sessions, pending)
    assert await queue.claim([TOPIC])
    await sql(sessions, f"DELETE FROM users WHERE id='{USER}'")
    await enqueue(sessions, pending)
    await enqueue(sessions, AnswerEvent(recipient_id=USER, reply_id=uuid4()))
    assert not await queue.process_notification((TOPIC,))
    # The e-mail copy of the first notice is scrubbed with the account as well.
    assert (
        await sql(
            sessions,
            "SELECT count(*) FROM outbox_events WHERE outcome='recipient_unavailable' AND payload IS NULL AND subject_id IS NULL",
        )
        == 3
    )
    assert (
        await sql(
            sessions,
            "SELECT outcome FROM outbox_events WHERE topic='notification.email'",
        )
        == "recipient_unavailable"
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
        await queue.process_notification((TOPIC,))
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
    assert await queue.process_notification((TOPIC,))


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
        task = asyncio.create_task(queue.process_notification((TOPIC,)))
        await asyncio.wait_for(claimed.wait(), 10)
        assert not task.done()
    assert await asyncio.wait_for(task, 10)
    assert await sql(sessions, "SELECT outcome FROM outbox_events") == "disabled"
    assert await PostgresNotifications(sessions).count_unread(uid) == 0


async def test_invalid_stored_body_is_quarantined(sessions):
    await enqueue(sessions)
    await sql(sessions, """UPDATE outbox_events SET payload='{"unknown":"synthetic"}'::jsonb""")
    assert await PostgresOutbox(sessions).process_notification((TOPIC,))
    assert (
        await sql(
            sessions,
            "SELECT count(*) FROM outbox_events WHERE outcome='invalid_payload' AND payload IS NULL",
        )
        == 1
    )
    assert await sql(sessions, "SELECT count(*) FROM notification_receipts") == 0


async def test_composed_producers_deliver_to_application_owner_and_question_author(
    delivery_database, sessions
):
    owner_id, owner_email = account(delivery_database, "owner")
    student_id, student_email = account(delivery_database, "student")
    query(
        delivery_database,
        "INSERT INTO student_profiles(user_id,skills) VALUES ($1,$2::jsonb)",
        student_id,
        json.dumps(["PyTorch"]),
    )
    owner = CurrentUser(id=owner_id, role="owner", verified=True)
    student = CurrentUser(id=student_id, role="student", verified=True)
    institution = uuid4()
    query(
        delivery_database,
        "INSERT INTO institutions (id, name) VALUES ($1, 'Synthetic')",
        institution,
    )
    app = create_app(
        database_url=url(delivery_database),
        notification_delivery=True,
        auth=AuthSettings(
            AccessTokenConfig(b"n" * 32, "delivery", "delivery"), CookieTransport(ORIGIN)
        ),
    )
    assert isinstance(app.state.interest_request_service.events, InterestNotifications)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN) as client,
    ):
        owner_auth = await login(client, owner_email)
        student_auth = await login(client, student_email)
        applications = app.state.application_service
        opportunity = await published(app.state.opportunity_service, owner, institution)

        boards = app.state.board_service
        board = await boards.opportunity_board(opportunity.id)
        question = await boards.create_thread(
            student, board.id, ThreadCreate(kind="question", title="Synthetic", body="Private text")
        )
        await sql(sessions, "ALTER TABLE outbox_events ADD CONSTRAINT reject_source CHECK (false)")
        with pytest.raises(OutboxUnavailable):
            await applications.apply(student, opportunity.id)
        with pytest.raises(OutboxUnavailable):
            await boards.reply(owner, question.id, ReplyCreate(body="Rolled back"))
        assert await sql(sessions, "SELECT count(*) FROM applications") == 0
        assert await sql(sessions, "SELECT count(*) FROM application_events") == 0
        assert await sql(sessions, "SELECT count(*) FROM posts WHERE kind='reply'") == 0
        assert await sql(sessions, "SELECT count(*) FROM credit_reward_events") == 1
        assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 0
        await sql(sessions, "ALTER TABLE outbox_events DROP CONSTRAINT reject_source")

        _, created = await applications.apply(student, opportunity.id)
        assert created and not (await applications.apply(student, opportunity.id))[1]
        await boards.reply(owner, question.id, ReplyCreate(body="Private answer"))

        assert await sql(sessions, "SELECT count(*) FROM credit_reward_events") == 2
        # Owner and student for the submission, the question author for the reply.
        assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 3
        assert (
            await sql(
                sessions, "SELECT count(*) FROM outbox_events WHERE payload::text LIKE '%Private%'"
            )
            == 0
        )
        env = {delivery_worker.ENABLE_ENV: "enabled", "DATABASE_URL": url(delivery_database)}
        assert await asyncio.gather(
            *(delivery_worker.main(("--once",), env) for _ in range(3))
        ) == [0, 0, 0]
        assert await delivery_worker.main(("--once",), env) == 0

        expected = {
            "owner": [("application_received", "application")],
            "student": [("answer", "post"), ("application_sent", "application")],
        }
        for actor, who in ((owner_auth, "owner"), (student_auth, "student")):
            inbox = await client.get("/notifications", headers=actor)
            assert inbox.status_code == 200
            items = inbox.json()["items"]
            assert sorted((n["kind"], n["target"]["kind"]) for n in items) == expected[who]
        assert await sql(sessions, "SELECT count(*) FROM notification_receipts") == 3


async def test_missing_delivery_schema_keeps_producers_and_worker_disabled():
    database = new_database("hidden_opportunities")
    try:
        database_url = url(database)
        default_app = create_app(database_url=database_url)
        async with default_app.router.lifespan_context(default_app):
            assert isinstance(default_app.state.application_service.events, NoApplicationEvents)
            assert isinstance(default_app.state.board_service.events, BoardCreditEvents)

        app = create_app(database_url=database_url, notification_delivery=True)
        with pytest.raises(RuntimeError, match="Notification delivery schema is unavailable"):
            async with app.router.lifespan_context(app):
                pytest.fail("The app started without the notification schema")

        env = {"DATABASE_URL": database_url}
        assert await delivery_worker.main(("--once",), env) == 0
        with pytest.raises(RuntimeError, match="Notification delivery schema is unavailable"):
            await delivery_worker.main(("--once",), env | {delivery_worker.ENABLE_ENV: "enabled"})
    finally:
        drop_database(database)


def test_delivery_revision_up_down_up_preserves_predecessor():
    name = new_database("hidden_opportunities")
    try:
        query(
            name,
            "INSERT INTO users (id,email,name,password_hash,role) VALUES ($1,'owner@example.test','Owner','unused','owner')",
            USER,
        )
        alembic(name, "upgrade", "011")
        assert query(name, "SELECT version_num FROM alembic_version")[0]["version_num"] == "011"
        assert query(name, "SELECT to_regclass('post_embeddings') IS NOT NULL AS found")[0]["found"]
        with pytest.raises(asyncpg.CheckViolationError):
            query(
                name,
                "INSERT INTO outbox_events(event_key,topic,fingerprint,payload) VALUES ('invalid','unknown','hash','{}')",
            )
        with pytest.raises(asyncpg.CheckViolationError):
            query(
                name,
                """INSERT INTO outbox_events(event_key,topic,fingerprint,payload,attempt_count)
                   VALUES ('invalid','board.answer_created','hash','{}',5)""",
            )
        with pytest.raises(asyncpg.CheckViolationError):
            query(
                name,
                """INSERT INTO outbox_events(event_key,topic,fingerprint,payload,outcome)
                   VALUES ('invalid','board.answer_created','hash','{}','created')""",
            )
        with pytest.raises(asyncpg.CheckViolationError):
            query(name, "INSERT INTO notification_preferences VALUES ($1,'unknown',true)", USER)
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            query(
                name,
                """INSERT INTO notifications
                   (id,recipient_id,event_key,kind,object_kind,object_id,created_at)
                   VALUES ($1,$2,'missing-receipt','answer_created','post',$1,now())""",
                uuid4(),
                USER,
            )
        query(
            name,
            """INSERT INTO outbox_events(event_key,topic,fingerprint,payload)
               VALUES ('shared-auth','auth.verification_requested','hash','{}')""",
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            query(
                name,
                """INSERT INTO outbox_events(event_key,topic,fingerprint,payload)
                   VALUES ('shared-auth','auth.verification_requested','hash','{}')""",
            )
        alembic(name, "downgrade", "hidden_opportunities")
        assert (
            query(name, "SELECT version_num FROM alembic_version")[0]["version_num"]
            == "hidden_opportunities"
        )
        assert query(
            name,
            """SELECT to_regclass('outbox_events') IS NULL
                   AND to_regclass('notifications') IS NULL
                   AND to_regclass('notification_receipts') IS NULL
                   AND to_regclass('notification_preferences') IS NULL
                   AND to_regprocedure('scrub_deleted_outbox_subject()') IS NULL AS removed""",
        )[0]["removed"]
        assert query(name, "SELECT id FROM users WHERE id=$1", USER)
        assert query(name, "SELECT to_regclass('post_embeddings') IS NOT NULL AS found")[0]["found"]

        alembic(name, "upgrade", "head")
        assert query(name, "SELECT count(*) AS count FROM outbox_events")[0]["count"] == 0
    finally:
        drop_database(name)
