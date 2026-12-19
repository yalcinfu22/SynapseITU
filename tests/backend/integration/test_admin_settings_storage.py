"""Opt-in PostgreSQL atomic settings regression for the unmounted admin candidate."""

import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.admin.models import SettingsAuditEvent
from app.admin.repository import SettingsWriteError
from app.admin.storage import AdminStore

pytestmark = pytest.mark.skipif(
    os.getenv("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Requires disposable loopback PostgreSQL with pgvector",
)
ROOT = Path(__file__).resolve().parents[3]


async def test_settings_and_audit_commit_and_rollback_together():
    name = "synapseitu_test_admin_" + uuid4().hex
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
                    "docs/database-design/drafts/admin-settings-audit.up.sql",
                ):
                    await conn.execute((ROOT / path).read_text())
                uid = uuid4()
                await conn.execute(
                    "INSERT INTO users(id,email,name,password_hash,role) "
                    "VALUES ($1,'admin@example.test','Synthetic','unused','admin')",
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
                    audit = SettingsAuditEvent(
                        admin_id=uid, target_ref="monthly_limit", occurred_at=datetime.now(UTC)
                    )
                    async with sessions() as db:
                        await AdminStore(db).set_with_audit(12, audit)
                    setting_sql = "SELECT value::int FROM app_settings WHERE key='monthly_limit'"
                    assert await conn.fetchval(setting_sql) == 12
                    assert (
                        await conn.fetchval(
                            "SELECT count(*) FROM admin_audit_events "
                            "WHERE admin_id=$1 AND action='settings.update' "
                            "AND target_ref='monthly_limit'",
                            uid,
                        )
                        == 1
                    )

                    # Fail the audit insert after the settings upsert.
                    await conn.execute(
                        "ALTER TABLE admin_audit_events ADD CHECK (action <> 'settings.update') "
                        "NOT VALID"
                    )
                    async with sessions() as db:
                        with pytest.raises(SettingsWriteError):
                            await AdminStore(db).set_with_audit(99, audit)
                    assert await conn.fetchval(setting_sql) == 12
                    assert await conn.fetchval("SELECT count(*) FROM admin_audit_events") == 1
                finally:
                    await engine.dispose()
            finally:
                await conn.close()
        finally:
            await control.execute(f'DROP DATABASE "{name}"')
    finally:
        await control.close()
