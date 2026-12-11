# ruff: noqa: F811
"""Disposable acceptance for the delivery worker: scan, enqueue, deliver and ``--once``."""

import os
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import text
from test_delivery_storage import USER, sql
from test_delivery_storage import sessions as delivery_sessions  # noqa: F401
from test_notification_producer_storage import (  # noqa: F401
    APPLICATION,
    OPP,
    producer_db,
    producer_schema,
)

from app import delivery_worker
from app.notifications.storage import PostgresNotifications

pytestmark = pytest.mark.skipif(
    os.getenv("SYNAPSEITU_TEST_POSTGRES") != "1"
    or os.getenv("SYNAPSEITU_TEST_PRODUCERS_POSTGRES") != "1",
    reason="Requires separate opt-in for disposable loopback PostgreSQL and producer schemas",
)
KEY = b"k" * 32
ORIGIN = "https://synapse.example"


async def one_pass(sessions, mailer=None):
    mailer = mailer or AsyncMock()
    await delivery_worker.process_once(sessions, KEY, mailer, origin=ORIGIN, deadlines=True)
    mailer.send.assert_not_awaited()  # Deadline notices are in-app only.


async def unread(sessions):
    return await PostgresNotifications(sessions).count_unread(USER)


async def deadline_rows(sessions):
    return await sql(
        sessions, "SELECT count(*) FROM outbox_events WHERE topic='deadline.approaching'"
    )


async def test_scan_enqueue_and_delivery_then_repeats_create_no_duplicates(producer_db):
    sessions = producer_db
    await one_pass(sessions)
    assert await deadline_rows(sessions) == 1 and await unread(sessions) == 1
    assert await sql(sessions, "SELECT outcome FROM outbox_events") == "created"
    for _ in range(2):
        await one_pass(sessions)
    assert await deadline_rows(sessions) == 1 and await unread(sessions) == 1


async def test_deadlines_are_ignored_unless_opted_in(producer_db):
    sessions = producer_db
    mailer = AsyncMock()
    await delivery_worker.process_once(sessions, KEY, mailer, origin=ORIGIN)
    assert await deadline_rows(sessions) == 0 and await unread(sessions) == 0


@pytest.mark.parametrize(
    ("offset", "notified"),
    [
        ("47 hours 59 minutes", True),
        ("48 hours", True),
        ("48 hours 1 minute", False),
        ("1 minute", True),
        ("-1 minute", False),
    ],
)
async def test_the_48_hour_window_boundary(producer_db, offset, notified):
    sessions = producer_db
    await sql(
        sessions,
        f"UPDATE opportunities SET deadline=statement_timestamp()+interval '{offset}' WHERE id='{OPP}'",
    )
    await one_pass(sessions)
    assert await unread(sessions) == int(notified)


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        # Moved inside the window: a new occurrence is notified.
        ("UPDATE opportunities SET deadline=now()+interval '30 hours'", 1),
        # Moved out of the window, closed or withdrawn: nothing is notified.
        ("UPDATE opportunities SET deadline=now()+interval '5 days'", 0),
        ("UPDATE opportunities SET status='closed'", 0),
        ("UPDATE applications SET status='withdrawn'", 0),
    ],
)
async def test_changes_after_a_scan_never_leave_a_stale_notice(producer_db, statement, expected):
    sessions = producer_db
    from app.notifications.deadlines import scan_deadlines

    assert (await scan_deadlines(sessions)).eligible_occurrences == 1
    await sql(sessions, statement)
    await one_pass(sessions)
    assert await unread(sessions) == expected


async def test_disabled_preference_suppresses_delivery_but_not_the_dedup_row(producer_db):
    sessions = producer_db
    await PostgresNotifications(sessions).save_preference(USER, "deadlines", False)
    await one_pass(sessions)
    await one_pass(sessions)
    assert await unread(sessions) == 0 and await deadline_rows(sessions) == 1


async def test_bounded_pagination_does_not_starve_later_recipients(producer_db):
    sessions = producer_db
    await sql(
        sessions,
        """INSERT INTO users(id,email,name,password_hash,role,verified_at)
           SELECT gen_random_uuid(),'bulk'||g||'@example.test','Synthetic','unused','student',now()
           FROM generate_series(1,130) g""",
    )
    await sql(
        sessions,
        f"""INSERT INTO applications(id,opportunity_id,student_id)
            SELECT gen_random_uuid(),'{OPP}',id FROM users WHERE email LIKE 'bulk%'""",
    )
    await one_pass(sessions)
    # Every page was scanned (131 > the 50-row page), though one pass delivers at most 100.
    assert await deadline_rows(sessions) == 131
    first = await sql(sessions, "SELECT count(*) FROM outbox_events WHERE outcome IS NOT NULL")
    assert 100 <= first < 131
    await one_pass(sessions)
    assert await sql(sessions, "SELECT count(*) FROM outbox_events WHERE outcome IS NULL") == 0
    assert await sql(sessions, "SELECT count(*) FROM notifications") == 131
    assert await deadline_rows(sessions) == 131


async def test_once_runs_against_the_disposable_database_without_smtp(producer_db, monkeypatch):
    sessions = producer_db
    async with sessions() as db:
        url = db.bind.url
    assert url.host == "127.0.0.1" and url.database.startswith("synapseitu_test_delivery_")
    sent = []

    class Recorder:
        def __init__(self, config):
            sent.append(config.host)

    monkeypatch.setattr(delivery_worker, "SmtpMailer", Recorder)
    env = {
        "SYNAPSEITU_DELIVERY_WORKER": "enabled",
        "SYNAPSEITU_DELIVERY_DEADLINES": "1",
        "DATABASE_URL": url.render_as_string(hide_password=False),
        "SYNAPSEITU_PUBLIC_ORIGIN": ORIGIN,
        "SYNAPSEITU_RECOVERY_KEY": "ab" * 32,
        "SMTP_HOST": "smtp.invalid",
        "SMTP_PORT": "465",
        "SMTP_SENDER": "noreply@synapse.example",
        "SMTP_SECURITY": "tls",
    }
    assert await delivery_worker.main(("--once",), env) == 0
    assert sent == ["smtp.invalid"]  # constructed only: the recorder has no network code
    assert await unread(sessions) == 1
    assert await delivery_worker.main(("--once",), env | {"SYNAPSEITU_DELIVERY_WORKER": "off"}) == 0
    assert await text_count(sessions) == 1


async def text_count(sessions):
    async with sessions() as db:
        return await db.scalar(text("SELECT count(*) FROM outbox_events"))
