"""Real PostgreSQL integration tests for two-stage N-05 account-deletion confirmation."""

import asyncio
import re
from unittest.mock import AsyncMock
from uuid import UUID

import asyncpg
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from postgres import alembic, drop_database, new_database, requires_postgres, url
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth.browser import CookieTransport
from app.auth.current_user import CurrentUser
from app.auth.deletion_confirmation import (
    AccountDeletionConfirmation,
    DeletionConfirmationDeliveryWorker,
    account_deletion_confirmation_router,
)
from app.auth.erasure import prepare_account_erasure
from app.auth.lifecycle import AuthService
from app.auth.passwords import hash_password
from app.auth.storage import SqlAuthRepository
from app.auth.tokens import AccessTokenConfig
from app.credits.ledger import Transfer, post_transfer, user_account
from app.errors import ApiError
from app.mailer import MailDeliveryError
from app.outbox import enqueue_file_erasure

STUDENT = CurrentUser(UUID(int=300), "student", True)
OTHER_STUDENT = CurrentUser(UUID(int=301), "student", True)
EMAIL = "n05-student@example.test"
OTHER_EMAIL = "n05-other@example.test"
PASSWORD = "synthetic n05 password"
CONFIG = AccessTokenConfig(b"N" * 32, "n05-test", "n05-test")
DELIVERY_KEY = b"K" * 32
ORIGIN = "https://n05.example"

pytestmark = requires_postgres


@pytest.fixture
async def n05_sessions():
    name = new_database(None)
    try:
        alembic(name, "upgrade", "head")
        database_url = url(name)
        conn = await asyncpg.connect(database_url)
        try:
            pw = hash_password(PASSWORD)
            await conn.execute(
                """INSERT INTO users(id,email,name,password_hash,role,verified_at)
                   VALUES ($1,$2,'Student',$4,'student',now()),
                          ($3,$5,'Other',$4,'student',now())""",
                STUDENT.id,
                EMAIL,
                OTHER_STUDENT.id,
                pw,
                OTHER_EMAIL,
            )
            await conn.execute(
                "INSERT INTO student_profiles(user_id) VALUES ($1),($2)",
                STUDENT.id,
                OTHER_STUDENT.id,
            )
        finally:
            await conn.close()
        engine = create_async_engine(
            database_url.replace("postgresql://", "postgresql+asyncpg://", 1),
            hide_parameters=True,
        )
        try:
            yield async_sessionmaker(engine, expire_on_commit=False)
        finally:
            await engine.dispose()
    finally:
        drop_database(name)


async def _login(sessions, email: str = EMAIL):
    async with sessions() as db:
        return await AuthService(SqlAuthRepository(db), CONFIG).login(email, PASSWORD)


def _extract_token(mailer: AsyncMock) -> str:
    assert mailer.send.await_count >= 1
    body = mailer.send.await_args.args[2]
    match = re.search(r"#delete-token=([A-Za-z0-9_-]{43})", body)
    assert match is not None, f"Token missing in confirmation email: {body}"
    return match.group(1)


async def _request_and_deliver(sessions, actor, access, mailer):
    async with sessions() as db:
        svc = AccountDeletionConfirmation(
            db, CONFIG, DELIVERY_KEY, prepare_account_erasure, enqueue_file_erasure
        )
        await svc.request(actor, access, PASSWORD, confirmed=True)
    worker = DeletionConfirmationDeliveryWorker(sessions, DELIVERY_KEY, mailer, ORIGIN)
    assert await worker.deliver_one()
    return _extract_token(mailer)


async def test_two_stage_deletion_nonce_only_and_cleans_up(n05_sessions):
    sessions = n05_sessions
    pair = await _login(sessions)
    mailer = AsyncMock()

    async with sessions() as db:
        svc = AccountDeletionConfirmation(
            db, CONFIG, DELIVERY_KEY, prepare_account_erasure, enqueue_file_erasure
        )
        await svc.request(STUDENT, pair.access_token, PASSWORD, confirmed=True)

    # Delivery job table stores only nonce metadata; no email, user ID, or raw token.
    async with sessions() as db:
        cols = (
            await db.scalars(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name='account_deletion_jobs' ORDER BY column_name"
                )
            )
        ).all()
        assert cols == ["attempts", "available_at", "claim_id", "created_at", "expires_at", "nonce"]
        job_count = await db.scalar(text("SELECT count(*) FROM account_deletion_jobs"))
        assert job_count == 1
        assert (
            await db.scalar(
                text(
                    "SELECT count(*) FROM auth_tokens WHERE user_id=:u AND purpose='account_deletion'"
                ),
                {"u": STUDENT.id},
            )
            == 1
        )
        # Mailer has NOT been called inside the request transaction.
        mailer.send.assert_not_awaited()

    worker = DeletionConfirmationDeliveryWorker(sessions, DELIVERY_KEY, mailer, ORIGIN)
    assert await worker.deliver_one()
    assert not await worker.deliver_one()
    mailer.send.assert_awaited_once()
    assert mailer.send.await_args.args[0] == EMAIL
    token = _extract_token(mailer)

    # Delivery job removed after send.
    async with sessions() as db:
        assert await db.scalar(text("SELECT count(*) FROM account_deletion_jobs")) == 0

    # Stage 2 consumes token and erases account atomically.
    async with sessions() as db:
        svc = AccountDeletionConfirmation(
            db, CONFIG, DELIVERY_KEY, prepare_account_erasure, enqueue_file_erasure
        )
        status = await svc.confirm(STUDENT, pair.access_token, PASSWORD, token, confirmed=True)
    assert status == "deleted"

    async with sessions() as db:
        assert (
            await db.scalar(text("SELECT count(*) FROM users WHERE id=:u"), {"u": STUDENT.id}) == 0
        )
        assert (
            await db.scalar(
                text("SELECT count(*) FROM auth_tokens WHERE user_id=:u"), {"u": STUDENT.id}
            )
            == 0
        )
        assert await db.scalar(text("SELECT count(*) FROM account_deletion_jobs")) == 0
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_log")) == 1
        # Unrelated user untouched.
        assert (
            await db.scalar(text("SELECT count(*) FROM users WHERE id=:u"), {"u": OTHER_STUDENT.id})
            == 1
        )


async def test_expired_replayed_superseded_and_wrong_user_tokens_rejected(n05_sessions):
    sessions = n05_sessions
    pair = await _login(sessions)
    other_pair = await _login(sessions, OTHER_EMAIL)
    mailer = AsyncMock()

    first_token = await _request_and_deliver(sessions, STUDENT, pair.access_token, mailer)
    second_token = await _request_and_deliver(sessions, STUDENT, pair.access_token, mailer)
    assert first_token != second_token

    # First token was revoked by second request.
    async with sessions() as db:
        svc = AccountDeletionConfirmation(
            db, CONFIG, DELIVERY_KEY, prepare_account_erasure, enqueue_file_erasure
        )
        with pytest.raises(ApiError) as exc:
            await svc.confirm(STUDENT, pair.access_token, PASSWORD, first_token, confirmed=True)
        assert exc.value.status == 422 and exc.value.code == "invalid_deletion_token"

    # Wrong user cannot use another user's token.
    async with sessions() as db:
        svc = AccountDeletionConfirmation(
            db, CONFIG, DELIVERY_KEY, prepare_account_erasure, enqueue_file_erasure
        )
        with pytest.raises(ApiError) as exc:
            await svc.confirm(
                OTHER_STUDENT, other_pair.access_token, PASSWORD, second_token, confirmed=True
            )
        assert exc.value.status == 422 and exc.value.code == "invalid_deletion_token"

    # Expire the second token.
    async with sessions.begin() as db:
        await db.execute(
            text(
                "UPDATE auth_tokens SET expires_at=clock_timestamp()-interval '1 second' "
                "WHERE user_id=:u AND purpose='account_deletion'"
            ),
            {"u": STUDENT.id},
        )
    async with sessions() as db:
        svc = AccountDeletionConfirmation(
            db, CONFIG, DELIVERY_KEY, prepare_account_erasure, enqueue_file_erasure
        )
        with pytest.raises(ApiError) as exc:
            await svc.confirm(STUDENT, pair.access_token, PASSWORD, second_token, confirmed=True)
        assert exc.value.status == 422 and exc.value.code == "invalid_deletion_token"

    # Fresh token succeeds once, replay fails.
    third_token = await _request_and_deliver(sessions, STUDENT, pair.access_token, mailer)
    async with sessions() as db:
        svc = AccountDeletionConfirmation(
            db, CONFIG, DELIVERY_KEY, prepare_account_erasure, enqueue_file_erasure
        )
        assert (
            await svc.confirm(STUDENT, pair.access_token, PASSWORD, third_token, confirmed=True)
            == "deleted"
        )
    async with sessions() as db:
        svc = AccountDeletionConfirmation(
            db, CONFIG, DELIVERY_KEY, prepare_account_erasure, enqueue_file_erasure
        )
        with pytest.raises(ApiError) as exc:
            await svc.confirm(STUDENT, pair.access_token, PASSWORD, third_token, confirmed=True)
        assert exc.value.status == 401


async def test_rollback_preserves_account_and_unconsumed_token(n05_sessions):
    sessions = n05_sessions
    pair = await _login(sessions)
    mailer = AsyncMock()
    token = await _request_and_deliver(sessions, STUDENT, pair.access_token, mailer)

    # Create a credit balance blocker so prepare_account_erasure fails.
    async with sessions.begin() as db:
        await db.execute(text("SELECT 1"))
        raw = (await (await db.connection()).get_raw_connection()).driver_connection
        account = await user_account(raw, STUDENT.id)
        assert await post_transfer(
            raw, Transfer("n05-blocker", "verified_post", "treasury", account, 2)
        )

    async with sessions() as db:
        svc = AccountDeletionConfirmation(
            db, CONFIG, DELIVERY_KEY, prepare_account_erasure, enqueue_file_erasure
        )
        with pytest.raises(ApiError) as exc:
            await svc.confirm(STUDENT, pair.access_token, PASSWORD, token, confirmed=True)
        assert exc.value.status == 409 and exc.value.code == "deletion_blocked"

    # Token remains unconsumed and account intact after rollback.
    async with sessions() as db:
        assert (
            await db.scalar(text("SELECT count(*) FROM users WHERE id=:u"), {"u": STUDENT.id}) == 1
        )
        assert (
            await db.scalar(
                text(
                    "SELECT count(*) FROM auth_tokens "
                    "WHERE user_id=:u AND purpose='account_deletion' AND consumed_at IS NULL"
                ),
                {"u": STUDENT.id},
            )
            == 1
        )
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_log")) == 0


async def test_concurrent_confirmation_allows_only_one(n05_sessions):
    sessions = n05_sessions
    pair = await _login(sessions)
    mailer = AsyncMock()
    token = await _request_and_deliver(sessions, STUDENT, pair.access_token, mailer)
    entered, release = asyncio.Event(), asyncio.Event()

    async def holding_prepare(db, uid):
        result = await prepare_account_erasure(db, uid)
        entered.set()
        await release.wait()
        return result

    async def confirm_once(prepare_fn):
        async with sessions() as db:
            svc = AccountDeletionConfirmation(
                db, CONFIG, DELIVERY_KEY, prepare_fn, enqueue_file_erasure
            )
            return await svc.confirm(STUDENT, pair.access_token, PASSWORD, token, confirmed=True)

    first = asyncio.create_task(confirm_once(holding_prepare))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        second = asyncio.create_task(confirm_once(prepare_account_erasure))
    finally:
        release.set()

    assert await asyncio.wait_for(first, timeout=5) == "deleted"
    with pytest.raises(ApiError) as exc:
        await asyncio.wait_for(second, timeout=5)
    assert exc.value.status in {401, 422}


async def test_delivery_retry_and_orphaned_job_after_erasure(n05_sessions):
    sessions = n05_sessions
    pair = await _login(sessions)
    mailer = AsyncMock()
    mailer.send.side_effect = MailDeliveryError("transient")

    async with sessions() as db:
        svc = AccountDeletionConfirmation(
            db, CONFIG, DELIVERY_KEY, prepare_account_erasure, enqueue_file_erasure
        )
        await svc.request(STUDENT, pair.access_token, PASSWORD, confirmed=True)

    worker = DeletionConfirmationDeliveryWorker(sessions, DELIVERY_KEY, mailer, ORIGIN)
    assert await worker.deliver_one()
    async with sessions() as db:
        assert await db.scalar(text("SELECT attempts FROM account_deletion_jobs")) == 1

    # Simulate user erased before retry runs: worker sends NO mail and deletes nonce row.
    async with sessions.begin() as db:
        await db.execute(text("DELETE FROM users WHERE id=:u"), {"u": STUDENT.id})
        await db.execute(text("UPDATE account_deletion_jobs SET available_at=clock_timestamp()"))

    mailer.send.reset_mock()
    mailer.send.side_effect = None
    assert await worker.deliver_one()
    mailer.send.assert_not_awaited()
    async with sessions() as db:
        assert await db.scalar(text("SELECT count(*) FROM account_deletion_jobs")) == 0


async def test_confirmation_router_endpoints_end_to_end(n05_sessions):
    sessions = n05_sessions
    transport = CookieTransport(ORIGIN)
    app = FastAPI()
    app.state.auth_service_factory = lambda: None
    from app.auth.api import service_factory
    from app.auth.lifecycle import DEFAULT_SESSION_POLICY

    app.state.auth_service_factory = service_factory(sessions, CONFIG, DEFAULT_SESSION_POLICY)
    app.include_router(
        account_deletion_confirmation_router(
            sessions, CONFIG, DELIVERY_KEY, transport, prepare_account_erasure, enqueue_file_erasure
        )
    )
    pair = await _login(sessions)
    mailer = AsyncMock()
    headers = {
        "Origin": ORIGIN,
        "X-Synapse-Request": "browser",
        "Authorization": f"Bearer {pair.access_token}",
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN) as client:
        req = await client.post(
            "/auth/account-deletions/requests",
            json={"confirmed": True, "password": PASSWORD},
            headers=headers,
        )
        assert req.status_code == 202 and req.json() == {"status": "confirmation_sent"}
        assert req.headers["cache-control"] == "no-store"

        worker = DeletionConfirmationDeliveryWorker(sessions, DELIVERY_KEY, mailer, ORIGIN)
        assert await worker.deliver_one()
        token = _extract_token(mailer)

        conf = await client.post(
            "/auth/account-deletions/confirm",
            json={"confirmed": True, "password": PASSWORD, "token": token},
            headers=headers,
        )
        assert conf.status_code == 201 and conf.json() == {"status": "deleted"}
        assert conf.headers["cache-control"] == "no-store"
