"""UC-18: a terminal import run and its administrator notices commit together."""

from uuid import uuid4

from postgres import add_user, drop_database, new_database, query, requires_postgres, url
from sqlalchemy import text

from app.db import create_engine, session_factory
from app.outbox import PostgresOutbox
from app.university_import.failure_notifications import TOPICS

pytestmark = requires_postgres


async def test_import_failure_notifies_only_active_admins_once():
    name = new_database()
    engine = create_engine(url(name))
    try:
        admin, disabled, demoted, suspended, student = (uuid4() for _ in range(5))
        for uid in (admin, disabled, demoted, suspended):
            add_user(name, uid, "admin")
        add_user(name, student, "student")
        query(name, "UPDATE users SET suspended_at=now() WHERE id=$1", suspended)
        query(
            name,
            "INSERT INTO notification_preferences VALUES ($1,'university_import_failures',false)",
            disabled,
        )
        run = uuid4()
        query(name, "INSERT INTO import_runs(id,outcome) VALUES ($1,'running')", run)
        # A rolled-back status update must not leave an intent behind.
        sessions = session_factory(engine)
        async with sessions() as db:
            await db.execute(
                text("UPDATE import_runs SET outcome='partial' WHERE id=:run"), {"run": run}
            )
            await db.rollback()
        assert not query(
            name, "SELECT event_key FROM outbox_events WHERE topic='university_import.failed'"
        )
        query(name, "UPDATE import_runs SET outcome='partial' WHERE id=$1", run)
        query(name, "UPDATE import_runs SET outcome='partial' WHERE id=$1", run)
        assert (
            len(
                query(
                    name,
                    "SELECT event_key FROM outbox_events WHERE topic='university_import.failed'",
                )
            )
            == 3
        )
        query(name, "UPDATE users SET role='student' WHERE id=$1", demoted)
        worker = PostgresOutbox(sessions)
        for _ in range(3):
            assert await worker.process_notification(TOPICS)
        assert not await worker.process_notification(TOPICS)
        notices = query(name, "SELECT recipient_id,kind,object_kind,object_id FROM notifications")
        assert [tuple(row) for row in notices] == [
            (admin, "university_import_failed", "university_import_run", run)
        ]
        assert sorted(
            row["outcome"]
            for row in query(
                name, "SELECT outcome FROM outbox_events WHERE topic='university_import.failed'"
            )
        ) == ["created", "disabled", "recipient_unavailable"]
        good = uuid4()
        query(name, "INSERT INTO import_runs(id,outcome) VALUES ($1,'running')", good)
        query(name, "UPDATE import_runs SET outcome='succeeded' WHERE id=$1", good)
        assert not await worker.process_notification(TOPICS)
    finally:
        await engine.dispose()
        drop_database(name)
