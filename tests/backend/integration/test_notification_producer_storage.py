"""Disposable acceptance for WBS-6.1 schema, atomic enqueue and deadline delivery."""

import os
import subprocess
from types import SimpleNamespace
from uuid import UUID

import asyncpg
import pytest
from sqlalchemy import text
from test_delivery_storage import OTHER, ROOT, USER, sql
from test_delivery_storage import sessions as delivery_sessions  # noqa: F401

from app.notifications.deadlines import DEADLINE_TOPIC, current_deadline, scan_deadlines
from app.notifications.producers import ApplicationNotifications
from app.notifications.storage import PostgresNotifications
from app.outbox import PostgresOutbox

pytestmark = pytest.mark.skipif(
    os.getenv("SYNAPSEITU_TEST_POSTGRES") != "1"
    or os.getenv("SYNAPSEITU_TEST_PRODUCERS_POSTGRES") != "1",
    reason="Requires separate opt-in for disposable loopback PostgreSQL and producer schemas",
)
PINNED = "002068ff6cb2aab8add7e6f076c0ceca773963f1"
OPP = UUID(int=501)
APPLICATION = UUID(int=502)
EVENT = UUID(int=503)
INSTITUTION = UUID(int=504)


@pytest.fixture(scope="module")
def producer_schema():
    return [
        subprocess.check_output(
            ["git", "show", f"{PINNED}:backend/migrations/{name}.up.sql"], cwd=ROOT
        )
        for name in (
            "002_opportunity_requirements",
            "003_boards_and_posts",
            "004_votes_answers_memberships_reports",
            "005_applications",
            "006_interest_requests",
        )
    ]


@pytest.fixture
async def producer_db(delivery_sessions, producer_schema):  # noqa: F811
    async with delivery_sessions() as db:
        url = db.bind.url
    assert url.host == "127.0.0.1" and url.database.startswith("synapseitu_test_delivery_")
    conn = await asyncpg.connect(
        host=url.host,
        port=url.port,
        database=url.database,
        user=url.username,
        password=url.password,
    )
    try:
        for ddl in producer_schema:
            await conn.execute(ddl.decode("utf-8"))
        await conn.execute("INSERT INTO institutions(id,name) VALUES ($1,'Synthetic')", INSTITUTION)
        await conn.execute("UPDATE users SET verified_at=now() WHERE id=$1", USER)
        await conn.execute("UPDATE users SET role='owner' WHERE id=$1", OTHER)
        await conn.execute(
            "INSERT INTO opportunities(id,owner_id,institution_id,title,description,deadline,status,published_at) "
            "VALUES ($1,$2,$3,'Synthetic','Synthetic opportunity',now()+interval '1 hour','open',now())",
            OPP,
            OTHER,
            INSTITUTION,
        )
        await conn.execute(
            "INSERT INTO applications(id,opportunity_id,student_id) VALUES ($1,$2,$3)",
            APPLICATION,
            OPP,
            USER,
        )
    finally:
        await conn.close()
    return delivery_sessions


async def test_source_history_and_outbox_roll_back_together(producer_db):
    sessions = producer_db
    application = SimpleNamespace(
        id=APPLICATION, opportunity_id=OPP, student_id=USER, status="submitted"
    )
    event = SimpleNamespace(
        id=EVENT,
        application_id=APPLICATION,
        actor_id=USER,
        new_status="submitted",
        previous_status=None,
    )

    async def submit(db):
        await db.execute(
            text("""
                INSERT INTO application_events(id,application_id,actor_id,previous_status,new_status)
                VALUES (:event,:app,:actor,NULL,'submitted')
            """),
            {"event": EVENT, "app": APPLICATION, "actor": USER},
        )
        await ApplicationNotifications(lambda: db).application_submitted(application, event)

    with pytest.raises(RuntimeError, match="abort source"):
        async with sessions.begin() as db:
            await submit(db)
            raise RuntimeError("abort source")
    assert await sql(sessions, "SELECT count(*) FROM application_events") == 0
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 0

    async with sessions.begin() as db:
        await submit(db)
        await ApplicationNotifications(lambda: db).application_submitted(application, event)
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 1
    queue = PostgresOutbox(sessions)
    assert await queue.process_notification(("application.status_changed",))
    assert await PostgresNotifications(sessions).count_unread(OTHER) == 1
    assert await PostgresNotifications(sessions).count_unread(USER) == 0


@pytest.mark.parametrize("change", ["deadline", "opportunity_closed", "withdrawn"])
async def test_stale_deadline_never_becomes_an_inbox_item(producer_db, change):
    sessions = producer_db
    assert (await scan_deadlines(sessions)).eligible_occurrences == 1
    queue = PostgresOutbox(sessions)
    assert not await queue.process_notification((DEADLINE_TOPIC,))
    if change == "deadline":
        await sql(
            sessions,
            f"UPDATE opportunities SET deadline=deadline+interval '1 day' WHERE id='{OPP}'",
        )
    elif change == "opportunity_closed":
        await sql(sessions, f"UPDATE opportunities SET status='closed' WHERE id='{OPP}'")
    else:
        await sql(sessions, f"UPDATE applications SET status='withdrawn' WHERE id='{APPLICATION}'")
    assert await queue.process_notification((DEADLINE_TOPIC,), deadline_check=current_deadline)
    assert await sql(sessions, "SELECT outcome FROM outbox_events") == "handled"
    assert await PostgresNotifications(sessions).count_unread(USER) == 0


async def test_deadline_replay_and_preferences_are_recipient_scoped(producer_db):
    sessions = producer_db
    notifications = PostgresNotifications(sessions)
    await notifications.save_preference(USER, "deadlines", False)
    await scan_deadlines(sessions)
    await scan_deadlines(sessions)
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 1
    queue = PostgresOutbox(sessions)
    assert await queue.process_notification((DEADLINE_TOPIC,), deadline_check=current_deadline)
    assert await sql(sessions, "SELECT outcome FROM notification_receipts") == "disabled"
    await notifications.save_preference(USER, "deadlines", True)
    await scan_deadlines(sessions)
    assert not await queue.process_notification((DEADLINE_TOPIC,), deadline_check=current_deadline)
    assert await notifications.count_unread(USER) == await notifications.count_unread(OTHER) == 0
