"""Opt-in PostgreSQL tests. Each run owns a fresh database on the local Compose server."""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from sqlalchemy import URL, text

from app.auth.lifecycle import AuthService, TokenPair
from app.auth.registration import RegistrationResult, RegistrationService
from app.auth.storage import SqlAuthRepository, SqlRegistrationRepository
from app.auth.tokens import AccessTokenConfig, digest_opaque_token
from app.db import create_engine, session_factory
from app.errors import ApiError

pytestmark = pytest.mark.skipif(
    os.getenv("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Requires opt-in local Compose PostgreSQL with pgvector",
)
ROOT = Path(__file__).resolve().parents[3]
DRAFT = ROOT / "docs/database-design/drafts"
PASSWORD = "synthetic private password"
EMAIL = "student@example.edu"
CONFIG = AccessTokenConfig(b"T" * 32, "test", "auth")


@pytest.fixture
async def sessions():
    name = "synapseitu_test_" + uuid4().hex
    options = dict(
        host="127.0.0.1",
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("POSTGRES_USER", "synapseitu"),
        password=os.getenv("POSTGRES_PASSWORD", "synapseitu-local"),
    )
    admin = await asyncpg.connect(database="postgres", **options)
    try:
        await admin.execute(f'CREATE DATABASE "{name}" TEMPLATE template0')
        try:
            conn = await asyncpg.connect(database=name, **options)
            try:
                await conn.execute((ROOT / "backend/migrations/001_baseline.up.sql").read_text())
                await conn.execute((DRAFT / "auth-sessions.up.sql").read_text())
                # A stand-in *table* for the separately owned outbox writer contract.
                await conn.execute(
                    "CREATE TABLE test_intents (user_id uuid PRIMARY KEY REFERENCES users(id))"
                )
            finally:
                await conn.close()
            url = URL.create(
                "postgresql",
                username=options["user"],
                password=options["password"],
                host=options["host"],
                port=options["port"],
                database=name,
            )
            engine = create_engine(url.render_as_string(hide_password=False))
            try:
                yield session_factory(engine)
            finally:
                await engine.dispose()
            conn = await asyncpg.connect(database=name, **options)
            try:
                await conn.execute((DRAFT / "auth-sessions.down.sql").read_text())
                assert await conn.fetchval(
                    "SELECT to_regclass('auth_sessions') IS NULL AND to_regclass('auth_tokens') IS NULL"
                )
            finally:
                await conn.close()
        finally:
            await admin.execute(f'DROP DATABASE "{name}"')
    finally:
        await admin.close()


async def enqueue(db, intent):
    await db.execute(text("INSERT INTO test_intents VALUES (:id)"), {"id": intent.user_id})


async def register(sessions, email=EMAIL, writer=enqueue):
    async with sessions() as db:
        return await RegistrationService(SqlRegistrationRepository(db, writer)).register(
            name="Synthetic", email=email, password=PASSWORD, role="student"
        )


async def call(sessions, method, *args, now=None):
    async with sessions() as db:
        service = AuthService(SqlAuthRepository(db), CONFIG, clock=lambda: now or datetime.now(UTC))
        return await getattr(service, method)(*args)


async def test_registration_race_and_durable_intent(sessions):
    results = await asyncio.gather(
        register(sessions), register(sessions, EMAIL.upper()), return_exceptions=True
    )
    assert sum(isinstance(x, RegistrationResult) for x in results) == 1
    assert [x.code for x in results if isinstance(x, ApiError)] == ["registration_conflict"]
    async with sessions() as db:
        assert (
            await db.scalar(
                text(
                    "SELECT count(*) FROM users WHERE verified_at IS NULL AND suspended_at IS NULL"
                )
            )
            == 1
        )
        assert await db.scalar(text("SELECT count(*) FROM test_intents")) == 1
        assert await db.scalar(text("SELECT count(*) FROM auth_sessions")) == 0


async def test_failed_handoff_rolls_back_both_writes(sessions):
    async def fail(db, intent):
        await enqueue(db, intent)
        await enqueue(db, intent)  # Real uniqueness violation after both inserts.

    with pytest.raises(ApiError) as e:
        await register(sessions, writer=fail)
    assert e.value.code == "registration_unavailable"
    async with sessions() as db:
        assert await db.scalar(text("SELECT count(*) FROM users")) == 0
        assert await db.scalar(text("SELECT count(*) FROM test_intents")) == 0


async def test_two_refreshes_one_success_then_family_revoked(sessions, monkeypatch):
    await register(sessions)
    first = await call(sessions, "login", EMAIL, PASSWORD)
    lock_refresh = SqlAuthRepository.lock_refresh
    ready = asyncio.Barrier(2)
    connections = set()

    async def compete(repo, digest):
        connections.add(await repo.db.scalar(text("SELECT pg_backend_pid()")))
        await asyncio.wait_for(ready.wait(), timeout=10)
        return await lock_refresh(repo, digest)

    with monkeypatch.context() as patch:
        patch.setattr(SqlAuthRepository, "lock_refresh", compete)
        results = await asyncio.gather(
            *(call(sessions, "refresh", first.refresh_token) for _ in range(2)),
            return_exceptions=True,
        )
    assert len(connections) == 2
    (success,) = [r for r in results if isinstance(r, TokenPair)]
    assert [e.status for e in results if isinstance(e, ApiError)] == [401]
    with pytest.raises(ApiError):
        await call(sessions, "resolve", success.access_token)
    with pytest.raises(ApiError):
        await call(sessions, "refresh", success.refresh_token)
    async with sessions() as db:
        assert (
            await db.scalar(text("SELECT count(*) FROM auth_tokens WHERE consumed_at IS NOT NULL"))
            == 1
        )
        digests = set((await db.scalars(text("SELECT digest FROM auth_tokens"))).all())
        assert digests == {
            digest_opaque_token(first.refresh_token),
            digest_opaque_token(success.refresh_token),
        }


async def test_expired_refresh_revocation_persists(sessions):
    now = datetime.now(UTC)
    await register(sessions)
    first = await call(sessions, "login", EMAIL, PASSWORD, now=now)
    with pytest.raises(ApiError):
        await call(sessions, "refresh", first.refresh_token, now=now + timedelta(days=7))
    async with sessions() as db:
        assert await db.scalar(text("SELECT revoked_at IS NOT NULL FROM auth_sessions"))


async def test_failed_rotation_leaves_previous_credentials_usable(sessions, monkeypatch):
    from app.auth import lifecycle

    await register(sessions)
    first = await call(sessions, "login", EMAIL, PASSWORD)
    with monkeypatch.context() as patch:
        # Fail the successor INSERT after consumption and access_jti replacement.
        patch.setattr(lifecycle, "generate_opaque_token", lambda: first.refresh_token)
        with pytest.raises(ApiError) as e:
            await call(sessions, "refresh", first.refresh_token)
        assert e.value.code == "auth_unavailable"
    assert (await call(sessions, "resolve", first.access_token)).role == "student"
    assert (
        await call(sessions, "refresh", first.refresh_token)
    ).refresh_token != first.refresh_token


async def test_role_status_and_logout_are_authoritative(sessions):
    await register(sessions)
    first = await call(sessions, "login", EMAIL, PASSWORD)
    second = await call(sessions, "login", EMAIL, PASSWORD)
    async with sessions.begin() as db:
        await db.execute(
            text("UPDATE users SET role='owner', verified_at=now(), suspended_at=now()")
        )
    user = await call(sessions, "resolve", first.access_token)
    assert user.role == "owner" and user.verified and user.suspended
    await call(sessions, "logout", first.refresh_token)
    with pytest.raises(ApiError):
        await call(sessions, "resolve", second.access_token)
