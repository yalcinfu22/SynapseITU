"""Deadline audience and paid-boost handoff against the owning PostgreSQL schemas."""

import asyncio
import json
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import asyncpg
import pytest
from postgres import requires_postgres, url
from sqlalchemy import text
from test_notification_delivery_storage import OTHER, USER, due, sql
from test_notification_delivery_storage import delivery_database as delivery_database
from test_notification_delivery_storage import sessions as sessions

from app.delivery_worker import process_once
from app.notifications.boost_bridge import forward_paid_boost
from app.notifications.deadlines import (
    DEADLINE_TOPIC,
    approaching,
    current_deadline,
    scan_deadlines,
)
from app.notifications.events import DeadlineEvent
from app.notifications.storage import PostgresNotifications
from app.outbox import OutboxUnavailable, PostgresOutbox, enqueue_notification

BOOST_TOPIC = "boost.settled"


@pytest.mark.parametrize(
    ("offset", "included"),
    [
        (timedelta(seconds=-1), False),
        (timedelta(0), False),
        (timedelta(seconds=1), True),
        (timedelta(hours=48), True),
        (timedelta(hours=48, microseconds=1), False),
    ],
)
def test_deadline_window_includes_48_hours_but_excludes_now(offset, included):
    now = datetime(2026, 12, 18, tzinfo=UTC)
    assert approaching(now + offset, now) is included


@pytest.fixture
async def deadline_case(sessions):
    institution, opportunity, interest = uuid4(), uuid4(), uuid4()
    async with sessions.begin() as db:
        await db.execute(text("UPDATE users SET verified_at=now() WHERE id=:id"), {"id": USER})
        await db.execute(text("UPDATE users SET role='owner' WHERE id=:id"), {"id": OTHER})
        await db.execute(
            text("INSERT INTO institutions(id,name) VALUES (:id,'Synthetic')"), {"id": institution}
        )
        deadline = await db.scalar(
            text("""
                INSERT INTO opportunities(id,owner_id,institution_id,title,description,deadline,status,published_at)
                VALUES (:id,:owner,:institution,'Opportunity','Description',now()+interval '1 hour','open',now())
                RETURNING deadline
            """),
            {"id": opportunity, "owner": OTHER, "institution": institution},
        )
        await db.execute(
            text("""
                INSERT INTO interest_requests(id,opportunity_id,student_id,owner_id,initiator,status,decided_at)
                VALUES (:id,:opportunity,:student,:owner,'student','accepted',now())
            """),
            {"id": interest, "opportunity": opportunity, "student": USER, "owner": OTHER},
        )
    return DeadlineEvent(recipient_id=USER, opportunity_id=opportunity, deadline_at=deadline)


@requires_postgres
async def test_deadline_uses_accepted_interest_and_deduplicates_utc_occurrences(
    sessions, deadline_case
):
    assert (await scan_deadlines(sessions)).eligible_occurrences == 1
    equivalent = deadline_case.model_copy(
        update={"deadline_at": deadline_case.deadline_at.astimezone(timezone(timedelta(hours=3)))}
    )
    async with sessions.begin() as db:
        await enqueue_notification(db, DEADLINE_TOPIC, equivalent.model_dump_json())
    await scan_deadlines(sessions)
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 1
    queue = PostgresOutbox(sessions)
    await process_once(queue)  # The production pass does not claim either new topic.
    assert not await queue.process_notification((DEADLINE_TOPIC,))
    assert await sql(sessions, "SELECT attempt_count FROM outbox_events") == 0
    assert await queue.process_notification((DEADLINE_TOPIC,), deadline_check=current_deadline)
    inbox = PostgresNotifications(sessions)
    assert await inbox.count_unread(USER) == 1
    assert await inbox.count_unread(OTHER) == 0
    assert (await inbox.list_inbox(USER, 1, None))[0].target.id == deadline_case.opportunity_id
    assert not await queue.process_notification((DEADLINE_TOPIC,), deadline_check=current_deadline)


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE interest_requests SET status='withdrawn'",
        "UPDATE opportunities SET status='closed'",
        "UPDATE opportunities SET deadline=now()+interval '2 hours'",
        "UPDATE users SET verified_at=NULL",
        "UPDATE users SET suspended_at=now()",
    ],
)
@requires_postgres
async def test_dispatch_discards_an_obsolete_deadline(sessions, deadline_case, change):
    assert (await scan_deadlines(sessions)).eligible_occurrences == 1
    await sql(sessions, change)
    queue = PostgresOutbox(sessions)
    assert await queue.process_notification((DEADLINE_TOPIC,), deadline_check=current_deadline)
    assert await sql(sessions, "SELECT outcome FROM outbox_events") == "handled"
    assert await sql(sessions, "SELECT count(*) FROM notifications") == 0


@requires_postgres
async def test_locked_deadline_retries_then_respects_preferences(sessions, deadline_case):
    assert (await scan_deadlines(sessions)).eligible_occurrences == 1
    queue = PostgresOutbox(sessions)
    async with sessions.begin() as db:
        await db.execute(text("SELECT id FROM interest_requests FOR UPDATE"))
        with pytest.raises(OutboxUnavailable) as failed:
            await queue.process_notification((DEADLINE_TOPIC,), deadline_check=current_deadline)
        assert failed.value.__context__ is None
    assert await sql(sessions, "SELECT attempt_count FROM outbox_events") == 1
    assert await sql(sessions, "SELECT count(*) FROM notification_receipts") == 0
    inbox = PostgresNotifications(sessions)
    assert await inbox.save_preference(USER, "deadlines", False)
    await due(sessions)
    assert await queue.process_notification((DEADLINE_TOPIC,), deadline_check=current_deadline)
    assert await sql(sessions, "SELECT outcome FROM outbox_events") == "disabled"
    assert await inbox.save_preference(USER, "deadlines", True)
    await scan_deadlines(sessions)
    assert not await queue.process_notification((DEADLINE_TOPIC,), deadline_check=current_deadline)
    assert await inbox.count_unread(USER) == 0


@pytest.fixture
async def credit_settlements(delivery_database):
    conn = await asyncpg.connect(url(delivery_database))
    paid_question, reward_question = uuid4(), uuid4()
    try:
        await conn.executemany(
            """INSERT INTO credit_notification_outbox
               (event_key,recipient_id,question_id,amount,boost_payout_amount)
               VALUES ($1,$2,$3,18,$4)""",
            [
                (f"question-settled:{reward_question}", OTHER, reward_question, 0),
                (f"question-settled:{paid_question}", USER, paid_question, 8),
            ],
        )
    finally:
        await conn.close()
    return paid_question


@requires_postgres
async def test_boost_handoff_is_atomic_and_reward_only_stays_with_credits(
    sessions, credit_settlements
):
    question = credit_settlements
    await sql(
        sessions,
        "ALTER TABLE outbox_events ADD CONSTRAINT reject_test_boost CHECK (topic <> 'boost.settled')",
    )
    with pytest.raises(OutboxUnavailable) as failed:
        await forward_paid_boost(sessions)
    assert failed.value.__context__ is None
    assert (
        await sql(
            sessions,
            "SELECT count(*) FROM credit_notification_outbox WHERE delivered_at IS NOT NULL",
        )
        == 0
    )
    await sql(sessions, "ALTER TABLE outbox_events DROP CONSTRAINT reject_test_boost")
    outcomes = await asyncio.gather(forward_paid_boost(sessions), forward_paid_boost(sessions))
    assert outcomes.count(True) == 1
    assert (
        await sql(
            sessions,
            "SELECT count(*) FROM credit_notification_outbox WHERE delivered_at IS NOT NULL",
        )
        == 1
    )
    assert await sql(
        sessions,
        "SELECT delivered_at IS NULL FROM credit_notification_outbox WHERE boost_payout_amount=0",
    )
    payload = json.loads(await sql(sessions, "SELECT payload::text FROM outbox_events"))
    assert payload == {
        "recipient_id": str(USER),
        "question_id": str(question),
        "event_key": f"question-settled:{question}",
    }

    queue = PostgresOutbox(sessions)
    await process_once(queue)
    assert await sql(sessions, "SELECT attempt_count FROM outbox_events") == 0
    assert await queue.process_notification((BOOST_TOPIC,))
    await sql(
        sessions,
        "UPDATE credit_notification_outbox SET delivered_at=NULL WHERE boost_payout_amount>0",
    )
    assert await forward_paid_boost(sessions)
    assert not await queue.process_notification((BOOST_TOPIC,))
    inbox = PostgresNotifications(sessions)
    assert await inbox.count_unread(USER) == 1
    assert await inbox.count_unread(OTHER) == 0
    assert (await inbox.list_inbox(USER, 1, None))[0].target.id == question


@requires_postgres
async def test_malformed_oldest_paid_settlement_does_not_block_handoff(
    sessions, credit_settlements
):
    await sql(
        sessions,
        """
        INSERT INTO credit_notification_outbox
            (event_key, recipient_id, question_id, amount, boost_payout_amount, created_at)
        SELECT 'invalid-key', recipient_id, gen_random_uuid(), amount, boost_payout_amount,
               created_at - interval '1 day'
        FROM credit_notification_outbox WHERE boost_payout_amount > 0
        """,
    )
    assert await forward_paid_boost(sessions)
    assert not await forward_paid_boost(sessions)
    assert await sql(
        sessions,
        "SELECT delivered_at IS NULL FROM credit_notification_outbox WHERE event_key='invalid-key'",
    )
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 1
    assert json.loads(await sql(sessions, "SELECT payload::text FROM outbox_events"))[
        "question_id"
    ] == str(credit_settlements)


@requires_postgres
async def test_deadline_scan_resumes_after_a_full_page(sessions, deadline_case):
    async with sessions.begin() as db:
        await db.execute(
            text("""
                INSERT INTO users(id,email,name,password_hash,role,verified_at)
                SELECT gen_random_uuid(),'deadline-'||g||'@example.test','Fixture','unused','student',now()
                FROM generate_series(1,50) AS g
            """)
        )
        await db.execute(
            text("""
                INSERT INTO interest_requests(id,opportunity_id,student_id,owner_id,initiator,status,decided_at)
                SELECT gen_random_uuid(),:opportunity,id,:owner,'owner','accepted',now()
                FROM users WHERE email LIKE 'deadline-%'
            """),
            {"opportunity": deadline_case.opportunity_id, "owner": OTHER},
        )
    first = await scan_deadlines(sessions)
    assert first.eligible_occurrences == 50 and first.next_after is not None
    second = await scan_deadlines(sessions, after=first.next_after)
    assert second.eligible_occurrences == 1 and second.next_after is None
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 51


@pytest.mark.parametrize(
    "status", ["submitted", "under_review", "accepted", "rejected", "withdrawn"]
)
@pytest.mark.parametrize("after_enqueue", [False, True])
@requires_postgres
async def test_any_application_excludes_deadline_recipient(
    sessions, deadline_case, status, after_enqueue
):
    if after_enqueue:
        assert (await scan_deadlines(sessions)).eligible_occurrences == 1
    async with sessions.begin() as db:
        await db.execute(
            text("""
                INSERT INTO applications(id,opportunity_id,student_id,status)
                VALUES (:id,:opportunity,:student,:status)
            """),
            {
                "id": uuid4(),
                "opportunity": deadline_case.opportunity_id,
                "student": USER,
                "status": status,
            },
        )
    assert (await scan_deadlines(sessions)).eligible_occurrences == 0
    queue = PostgresOutbox(sessions)
    assert (
        await queue.process_notification((DEADLINE_TOPIC,), deadline_check=current_deadline)
        == after_enqueue
    )
    assert await sql(sessions, "SELECT count(*) FROM notifications") == 0


@pytest.mark.parametrize("status", ["pending", "declined", "withdrawn"])
@requires_postgres
async def test_only_accepted_interest_qualifies(sessions, deadline_case, status):
    async with sessions.begin() as db:
        await db.execute(
            text("""
                UPDATE interest_requests SET status=:status,
                    decided_at=CASE WHEN :status='pending' THEN NULL ELSE now() END
            """),
            {"status": status},
        )
    assert (await scan_deadlines(sessions)).eligible_occurrences == 0
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 0
