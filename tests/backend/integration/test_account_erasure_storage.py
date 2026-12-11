# ruff: noqa: F811
"""Disposable acceptance for account erasure with the real outbox writer and file worker."""

import asyncio
import os
from dataclasses import replace
from uuid import uuid4

import pytest
from sqlalchemy import text
from test_admin_storage import (  # noqa: F401
    CONFIG,
    DRAFT,
    PASSWORD,
    ROOT,
    STUDENT,
    encoded,
    login,
    sessions,
)

from app.auth.deletion import AccountDeletion, SqlAccountDeletion
from app.auth.lifecycle import AuthService
from app.auth.registration import VerificationDeliveryIntent
from app.auth.storage import SqlAuthRepository
from app.errors import ApiError
from app.outbox import PostgresOutbox, enqueue_file_erasure, enqueue_verification

pytestmark = pytest.mark.skipif(
    os.getenv("SYNAPSEITU_TEST_POSTGRES") != "1"
    and os.getenv("SYNAPSEITU_TEST_ADMIN_POSTGRES") != "1",
    reason="Requires opt-in disposable loopback PostgreSQL",
)


@pytest.fixture
async def erasure_sessions(sessions):
    baseline = (ROOT / "backend/migrations/001_baseline.up.sql").read_text()
    async with sessions.begin() as db:
        await db.execute(text("SELECT 1"))
        connection = await db.connection()
        raw = await connection.get_raw_connection()
        await raw.driver_connection.execute(
            baseline[
                baseline.index("CREATE TABLE student_profiles") : baseline.index(
                    "CREATE TABLE opportunity_embeddings"
                )
            ]
        )
        for name in ("delivery", "account-erasure"):
            await raw.driver_connection.execute((DRAFT / f"{name}.up.sql").read_text())
        await db.execute(
            text("INSERT INTO student_profiles(user_id) VALUES (:id)"), {"id": STUDENT.id}
        )
    return sessions


async def delete_test_account(sessions, actor, access, prepare):
    async def no_live_confirmation(db, _user):
        # This test adapter acknowledges the callback without contacting any delivery system.
        assert db.in_transaction()

    async with sessions() as db:
        store = SqlAccountDeletion(db, prepare, no_live_confirmation, enqueue_file_erasure)
        return await AccountDeletion(store, CONFIG).delete(actor, access, PASSWORD, confirmed=True)


async def test_account_erasure_cascades_and_scrubs_pending_intent(erasure_sessions):
    sessions = erasure_sessions
    pair = await login(sessions, STUDENT)
    another = await login(sessions, STUDENT)
    object_id = uuid4()
    async with sessions.begin() as db:
        await enqueue_verification(db, VerificationDeliveryIntent(STUDENT.id))
        await db.execute(
            text("""
            INSERT INTO notification_preferences(user_id,event_type,enabled) VALUES (:id,'answers',false)
        """),
            {"id": STUDENT.id},
        )

    async def prepare(db, uid):
        assert db.in_transaction() and uid == STUDENT.id
        return (object_id,)

    assert (
        await delete_test_account(sessions, STUDENT, pair.access_token, prepare)
        == "deletion_in_progress"
    )
    async with sessions() as db:
        for table, field in [
            ("users", "id"),
            ("student_profiles", "user_id"),
            ("auth_sessions", "user_id"),
            ("auth_tokens", "user_id"),
            ("notification_preferences", "user_id"),
        ]:
            assert (
                await db.scalar(
                    text(f"SELECT count(*) FROM {table} WHERE {field}=:uid"), {"uid": STUDENT.id}
                )
                == 0
            )
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_log")) == 1
        assert await db.scalar(
            text("""
            SELECT payload IS NULL AND subject_id IS NULL AND outcome='recipient_unavailable'
            FROM outbox_events WHERE topic='auth.verification_requested'
        """)
        )
        assert await db.scalar(text("SELECT object_id FROM account_erasure_files")) == object_id

    async def remove_synthetic_file(target):
        assert target == object_id

    assert await PostgresOutbox(sessions).process_file_erasure(remove_synthetic_file)
    async with sessions() as db:
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_files")) == 0
    async with sessions() as db:
        with pytest.raises(ApiError):
            await AuthService(SqlAuthRepository(db), CONFIG).refresh(another.refresh_token)


@pytest.mark.parametrize("blocker", ["audit", "owner", "dispatch", "policy"])
async def test_account_erasure_blockers_roll_back(erasure_sessions, blocker):
    sessions = erasure_sessions
    actor = STUDENT
    async with sessions.begin() as db:
        if blocker == "audit":
            await db.execute(
                text("""
                INSERT INTO admin_audit_events (id,admin_id,action,target_type,target_ref,occurred_at)
                VALUES (:event,:uid,'test','synthetic','none',clock_timestamp())
            """),
                {"event": uuid4(), "uid": actor.id},
            )
        elif blocker == "owner":
            actor = replace(actor, role="owner")
            await db.execute(text("UPDATE users SET role='owner' WHERE id=:id"), {"id": actor.id})
            institution = uuid4()
            await db.execute(
                text("INSERT INTO institutions(id,name) VALUES (:id,'Synthetic')"),
                {"id": institution},
            )
            await db.execute(
                text("""
                INSERT INTO opportunities(id,owner_id,institution_id,title,description,deadline)
                VALUES (:id,:uid,:institution,'Synthetic','Description',clock_timestamp())
            """),
                {"id": uuid4(), "uid": actor.id, "institution": institution},
            )
        elif blocker == "dispatch":
            await enqueue_verification(db, VerificationDeliveryIntent(actor.id))
            await db.execute(text("UPDATE outbox_events SET dispatch_started=true"))
    pair = await login(sessions, actor)

    async def prepare(db, uid):
        assert blocker == "policy"
        await db.execute(text("DELETE FROM student_profiles WHERE user_id=:id"), {"id": uid})
        raise ApiError(409, "deletion_blocked", "Account deletion needs further review.")

    with pytest.raises(ApiError, match="Account deletion needs further review"):
        await delete_test_account(sessions, actor, pair.access_token, prepare)
    async with sessions() as db:
        assert (
            await AuthService(SqlAuthRepository(db), CONFIG).resolve(pair.access_token)
        ).id == actor.id
        assert await db.scalar(text("SELECT count(*) FROM student_profiles")) == 1
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_log")) == 0


async def test_account_erasure_serializes_with_duplicate_login_and_refresh(erasure_sessions):
    sessions = erasure_sessions
    pair = await login(sessions, STUDENT)
    reached = asyncio.Event()
    release = asyncio.Event()

    async def prepare(_db, _uid):
        reached.set()
        await release.wait()
        return ()

    async def refresh():
        async with sessions() as db:
            return await AuthService(SqlAuthRepository(db), CONFIG).refresh(pair.refresh_token)

    first = asyncio.create_task(delete_test_account(sessions, STUDENT, pair.access_token, prepare))
    try:
        await asyncio.wait_for(reached.wait(), timeout=5)
        others = [
            asyncio.create_task(delete_test_account(sessions, STUDENT, pair.access_token, prepare)),
            asyncio.create_task(login(sessions, STUDENT)),
            asyncio.create_task(refresh()),
        ]
    finally:
        release.set()
    assert await asyncio.wait_for(first, timeout=5) == "deleted"
    results = await asyncio.wait_for(asyncio.gather(*others, return_exceptions=True), timeout=5)
    assert all(isinstance(result, ApiError) and result.status == 401 for result in results)
