"""Opt-in PostgreSQL replay regression for the unmounted notification candidate."""

import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.notifications.events import AnswerEvent, delivery_for, parse_event
from app.notifications.models import DeliveryOutcome
from app.notifications.storage import PostgresNotifications

pytestmark = pytest.mark.skipif(
    os.getenv("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Requires disposable loopback PostgreSQL with pgvector",
)
ROOT = Path(__file__).resolve().parents[3]


async def test_producer_event_replay_counts_once():
    name = "synapseitu_test_notification_" + uuid4().hex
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
                for path in (
                    "backend/migrations/001_baseline.up.sql",
                    "backend/migrations/011_notification_delivery.up.sql",
                ):
                    await conn.execute((ROOT / path).read_text())
                uid = uuid4()
                await conn.execute(
                    "INSERT INTO users(id,email,name,password_hash,role) "
                    "VALUES ($1,'replay@example.test','Synthetic','unused','student')",
                    uid,
                )
                url = URL.create(
                    "postgresql+asyncpg",
                    username=opts["user"],
                    password=opts["password"],
                    host=opts["host"],
                    port=opts["port"],
                    database=name,
                )
                engine = create_async_engine(url)
                try:
                    sessions = async_sessionmaker(engine, expire_on_commit=False)
                    repo = PostgresNotifications(sessions)
                    payload = AnswerEvent(recipient_id=uid, reply_id=uuid4()).model_dump_json()
                    first = delivery_for(
                        parse_event("board.answer_created", payload), datetime.now(UTC)
                    )
                    replay = delivery_for(
                        parse_event("board.answer_created", payload), datetime.now(UTC)
                    )
                    assert first.event_key == replay.event_key
                    assert first.notification.id != replay.notification.id
                    assert await repo.count_unread(uid) == 0
                    assert (
                        await repo.deliver_once(first, default_enabled=True)
                        == DeliveryOutcome.CREATED
                    )
                    assert await repo.count_unread(uid) == 1
                    assert (
                        await repo.deliver_once(replay, default_enabled=True)
                        == DeliveryOutcome.DUPLICATE
                    )
                    assert await repo.count_unread(uid) == 1
                    async with sessions() as db:
                        assert await db.scalar(text("SELECT count(*) FROM notifications")) == 1
                        assert (
                            await db.scalar(text("SELECT count(*) FROM notification_receipts")) == 1
                        )
                    assert (
                        await conn.fetchval("SELECT id FROM notifications") == first.notification.id
                    )
                finally:
                    await engine.dispose()
            finally:
                await conn.close()
        finally:
            await control.execute(f'DROP DATABASE "{name}"')
    finally:
        await control.close()
