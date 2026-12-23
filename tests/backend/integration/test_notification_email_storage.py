"""Both sides of a submission, discussion replies and e-mail copies on PostgreSQL."""

from uuid import UUID

import asyncpg
import pytest
from postgres import alembic, drop_database, new_database, query, requires_postgres, url
from sqlalchemy import text

from app.db import create_engine, session_factory
from app.notifications.email import NotificationMailer
from app.notifications.events import AnswerEvent, ApplicationSubmittedEvent
from app.notifications.storage import PostgresNotifications
from app.outbox import EMAIL_TOPIC, PostgresOutbox, enqueue_notification

pytestmark = requires_postgres
STUDENT = UUID(int=201)
OWNER = UUID(int=202)
APPLICATION = UUID(int=203)
REPLY = UUID(int=204)


@pytest.fixture
async def sessions():
    name = new_database()
    try:
        conn = await asyncpg.connect(url(name))
        try:
            await conn.executemany(
                "INSERT INTO users(id,email,name,password_hash,role) VALUES ($1,$2,'Synthetic','unused',$3)",
                [
                    (STUDENT, "student@example.test", "student"),
                    (OWNER, "owner@example.test", "owner"),
                ],
            )
        finally:
            await conn.close()
        engine = create_engine(url(name))
        try:
            yield session_factory(engine)
        finally:
            await engine.dispose()
    finally:
        drop_database(name)


class Mailbox:
    def __init__(self):
        self.sent = []

    async def send(self, to, subject, body):
        self.sent.append((to, subject, body))


async def rows(sessions, statement, **params):
    async with sessions() as db:
        return (await db.execute(text(statement), params)).all()


async def submit(sessions):
    async with sessions.begin() as db:
        for who, side in ((OWNER, "owner"), (STUDENT, "student")):
            event = ApplicationSubmittedEvent(
                recipient_id=who, application_id=APPLICATION, side=side
            )
            await enqueue_notification(db, "application.submitted", event.model_dump_json())


async def drain(queue, topics):
    while await queue.process_notification(topics):
        pass


async def test_a_submission_notifies_both_sides_in_app_and_by_email(sessions):
    queue = PostgresOutbox(sessions)
    await submit(sessions)
    await submit(sessions)  # A replay of the same submission changes nothing.
    await drain(queue, ("application.submitted",))

    notices = await rows(
        sessions, "SELECT recipient_id, kind, object_id FROM notifications ORDER BY kind"
    )
    assert [tuple(r) for r in notices] == [
        (OWNER, "application_received", APPLICATION),
        (STUDENT, "application_sent", APPLICATION),
    ]
    jobs = await rows(
        sessions,
        "SELECT subject_id, payload FROM outbox_events WHERE topic=:topic AND outcome IS NULL",
        topic=EMAIL_TOPIC,
    )
    assert {job.subject_id for job in jobs} == {OWNER, STUDENT}
    # The job names only the notice: no address, name or text of anyone.
    assert all(set(job.payload) == {"notification_id"} for job in jobs)

    mailbox = Mailbox()
    sender = NotificationMailer(sessions, mailbox, "https://synapse.test")
    while await sender.deliver_one():
        pass
    assert sorted((to, "application" in subject) for to, subject, _ in mailbox.sent) == [
        ("owner@example.test", True),
        ("student@example.test", True),
    ]
    assert all("https://synapse.test/inbox" in body for _, _, body in mailbox.sent)
    outcomes = await rows(
        sessions, "SELECT outcome FROM outbox_events WHERE topic=:topic", topic=EMAIL_TOPIC
    )
    assert [r.outcome for r in outcomes] == ["handled", "handled"]
    assert not await sender.deliver_one()


async def test_email_off_keeps_the_in_app_notice_and_queues_no_copy(sessions):
    store = PostgresNotifications(sessions)
    assert await store.save_email_preference(
        STUDENT, "application_status", False, default_enabled=True
    )
    assert await store.read_preferences(STUDENT) == {"application_status": True}
    assert await store.read_email_preferences(STUDENT) == {"application_status": False}
    # Saving the in-app switch afterwards keeps the stored e-mail switch.
    assert await store.save_preference(STUDENT, "application_status", True)
    assert await store.read_email_preferences(STUDENT) == {"application_status": False}

    await submit(sessions)
    await drain(PostgresOutbox(sessions), ("application.submitted",))
    notices = await rows(sessions, "SELECT recipient_id FROM notifications")
    assert {r.recipient_id for r in notices} == {OWNER, STUDENT}
    jobs = await rows(
        sessions, "SELECT subject_id FROM outbox_events WHERE topic=:topic", topic=EMAIL_TOPIC
    )
    assert [r.subject_id for r in jobs] == [OWNER]


async def test_in_app_off_sends_neither(sessions):
    store = PostgresNotifications(sessions)
    assert await store.save_preference(OWNER, "application_status", False)
    await submit(sessions)
    await drain(PostgresOutbox(sessions), ("application.submitted",))
    notices = await rows(sessions, "SELECT recipient_id FROM notifications")
    assert {r.recipient_id for r in notices} == {STUDENT}
    jobs = await rows(
        sessions, "SELECT subject_id FROM outbox_events WHERE topic=:topic", topic=EMAIL_TOPIC
    )
    assert [r.subject_id for r in jobs] == [STUDENT]


async def test_a_discussion_reply_is_its_own_kind(sessions):
    async with sessions.begin() as db:
        event = AnswerEvent(recipient_id=STUDENT, reply_id=REPLY, parent_kind="discussion")
        await enqueue_notification(db, "board.answer_created", event.model_dump_json())
    await drain(PostgresOutbox(sessions), ("board.answer_created",))
    notices = await rows(sessions, "SELECT kind, object_kind, object_id FROM notifications")
    assert [tuple(r) for r in notices] == [("reply", "post", REPLY)]


async def test_a_suspended_recipient_gets_no_mail(sessions):
    await submit(sessions)
    await drain(PostgresOutbox(sessions), ("application.submitted",))
    async with sessions.begin() as db:
        await db.execute(text("UPDATE users SET suspended_at=now() WHERE id=:id"), {"id": OWNER})
    mailbox = Mailbox()
    sender = NotificationMailer(sessions, mailbox, "https://synapse.test")
    while await sender.deliver_one():
        pass
    assert [to for to, _, _ in mailbox.sent] == ["student@example.test"]
    # A finished job keeps neither its payload nor its recipient.
    outcomes = await rows(
        sessions,
        "SELECT subject_id, payload, outcome FROM outbox_events WHERE topic=:topic",
        topic=EMAIL_TOPIC,
    )
    assert sorted(r.outcome for r in outcomes) == ["handled", "recipient_unavailable"]
    assert all(r.subject_id is None and r.payload is None for r in outcomes)


def test_the_migration_goes_down_and_up_again():
    name = new_database()
    try:
        alembic(name, "downgrade", "chat_conversations")
        columns = query(
            name,
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name='notification_preferences'",
        )
        assert "email_enabled" not in {row[0] for row in columns}
        alembic(name, "upgrade", "head")
    finally:
        drop_database(name)
