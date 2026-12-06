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
from app.auth.recovery import PasswordRecovery, ResetDeliveryIntent
from app.auth.registration import RegistrationResult, RegistrationService
from app.auth.storage import SqlAuthRepository, SqlRegistrationRepository
from app.auth.tokens import AccessTokenConfig, digest_opaque_token, generate_opaque_token
from app.auth.verification_store import VerificationStore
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
                await conn.execute("CREATE TABLE test_reset_outbox (nonce text PRIMARY KEY)")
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


async def test_verification_domain_proof_rollback_and_single_winner(sessions):
    await register(sessions)
    token = generate_opaque_token()
    institution = uuid4()
    async with sessions.begin() as db:
        uid = await db.scalar(text("SELECT id FROM users"))
        store = VerificationStore(db)
        assert await store.record_issued_token(uid, EMAIL, token)
        digest, remaining = (
            await db.execute(
                text(
                    "SELECT digest, extract(epoch FROM expires_at-clock_timestamp()) "
                    "FROM auth_tokens WHERE purpose='verify'"
                )
            )
        ).one()
        assert digest != token and 86390 < remaining <= 86400
        assert await store.consume_and_verify(uid, token) == "domain_not_allowed"
        await db.execute(
            text("INSERT INTO institutions (id, name) VALUES (:id, 'Test')"), {"id": institution}
        )
        await db.execute(
            text(
                "INSERT INTO institution_domains (domain,institution_id) VALUES ('example.edu',:id)"
            ),
            {"id": institution},
        )

    async with sessions() as db, db.begin():
        assert await VerificationStore(db).consume_and_verify(uid, token) == "verified"
        await db.rollback()
    async with sessions.begin() as db:
        assert await db.scalar(text("SELECT verified_at IS NULL FROM users"))
        assert await db.scalar(text("SELECT consumed_at IS NULL FROM auth_tokens"))

    async def redeem():
        async with sessions.begin() as db:
            return await VerificationStore(db).consume_and_verify(uid, token)

    assert sorted(await asyncio.gather(redeem(), redeem())) == ["invalid", "verified"]
    async with sessions.begin() as db:
        assert await db.scalar(text("SELECT institution_id FROM users")) == institution
        assert await db.scalar(text("SELECT consumed_at IS NOT NULL FROM auth_tokens"))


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


RESET_KEY = b"synthetic recovery test key only!"
NEW_PASSWORD = "  new synthetic password  "


async def reset_enqueue(db, intent):
    await db.execute(text("INSERT INTO test_reset_outbox VALUES (:nonce)"), {"nonce": intent.nonce})


async def recovery_call(sessions, method, *args, now=None):
    async with sessions() as db:
        service = PasswordRecovery(
            SqlAuthRepository(db), RESET_KEY, clock=lambda: now or datetime.now(UTC)
        )
        return await getattr(service, method)(*args)


async def link(sessions, email=EMAIL, now=None):
    intents = []

    async def enqueue_one(db, intent):
        await reset_enqueue(db, intent)
        intents.append(intent.nonce)

    await recovery_call(sessions, "request", email, enqueue_one, now=now)
    async with sessions() as db:
        nonce = await db.scalar(
            text("SELECT nonce FROM test_reset_outbox WHERE nonce=:n"), {"n": intents[0]}
        )
    return await recovery_call(sessions, "prepare_delivery", ResetDeliveryIntent(nonce), now=now)


async def test_reset_deliveries_and_digest_expiry(sessions):
    now = datetime.now(UTC)
    await register(sessions)
    assert await link(sessions, "missing@example.edu", now) is None
    mail = await link(sessions, now=now)
    assert mail.email == EMAIL
    async with sessions() as db:
        row = (
            await db.execute(
                text("SELECT digest, expires_at FROM auth_tokens WHERE purpose='reset'")
            )
        ).one()
        assert tuple(row) == (digest_opaque_token(mail.token), now + timedelta(minutes=30))
        jobs = (await db.scalars(text("SELECT nonce FROM test_reset_outbox"))).all()
        assert len(jobs) == 2 and mail.token not in jobs
    with pytest.raises(ApiError, match="new password reset link"):
        await recovery_call(
            sessions, "complete", mail.token, NEW_PASSWORD, now=now + timedelta(minutes=30)
        )
    await recovery_call(
        sessions,
        "complete",
        mail.token,
        NEW_PASSWORD,
        now=now + timedelta(minutes=30, microseconds=-1),
    )


@pytest.mark.parametrize("email", [EMAIL, "missing@example.edu"])
async def test_request_outbox_failure_is_generic_and_atomic(sessions, email):
    await register(sessions)

    async def fail(db, intent):
        await reset_enqueue(db, intent)
        await reset_enqueue(db, intent)  # Violate the test outbox's unique key.

    with pytest.raises(ApiError) as e:
        await recovery_call(sessions, "request", email, fail)
    assert (e.value.status, e.value.code) == (503, "auth_unavailable")
    async with sessions() as db:
        assert await db.scalar(text("SELECT count(*) FROM test_reset_outbox")) == 0
        assert await db.scalar(text("SELECT count(*) FROM auth_tokens WHERE purpose='reset'")) == 0


@pytest.mark.parametrize("same_link", [True, False])
async def test_concurrent_redemptions_have_one_winner(sessions, monkeypatch, same_link):
    await register(sessions)
    old = [await call(sessions, "login", EMAIL, PASSWORD) for _ in range(2)]
    a, b = await link(sessions), await link(sessions)
    ready = asyncio.Barrier(2)
    connections = set()
    original = SqlAuthRepository.lock_user

    async def compete(repo, owner):
        pid = await repo.db.scalar(text("SELECT pg_backend_pid()"))
        if pid not in connections:
            connections.add(pid)
            await asyncio.wait_for(ready.wait(), timeout=10)
        return await original(repo, owner)

    with monkeypatch.context() as patch:
        patch.setattr(SqlAuthRepository, "lock_user", compete)
        results = await asyncio.gather(
            recovery_call(sessions, "complete", a.token, NEW_PASSWORD),
            recovery_call(sessions, "complete", a.token if same_link else b.token, NEW_PASSWORD),
            return_exceptions=True,
        )
    assert len(connections) == 2
    assert results.count(None) == 1
    assert [e.code for e in results if isinstance(e, ApiError)] == ["invalid_reset"]
    async with sessions() as db:
        assert (
            await db.scalar(
                text(
                    "SELECT count(*) FROM auth_tokens WHERE purpose='reset' AND consumed_at IS NOT NULL"
                )
            )
            == 1
        )
        assert (
            await db.scalar(
                text(
                    "SELECT count(*) FROM auth_tokens WHERE purpose='reset' AND revoked_at IS NOT NULL"
                )
            )
            == 1
        )
    for pair in old:
        with pytest.raises(ApiError):
            await call(sessions, "resolve", pair.access_token)
        with pytest.raises(ApiError):
            await call(sessions, "refresh", pair.refresh_token)
    with pytest.raises(ApiError):
        await call(sessions, "login", EMAIL, PASSWORD)
    await call(sessions, "login", EMAIL, NEW_PASSWORD)


async def test_failed_password_change_rolls_back_all_credentials(sessions, monkeypatch):
    await register(sessions)
    old = await call(sessions, "login", EMAIL, PASSWORD)
    a, b = await link(sessions), await link(sessions)
    original = SqlAuthRepository.revoke_account_credentials

    async def fail(repo, owner, now):
        await original(repo, owner, now)
        await repo.db.execute(text("SELECT 1/0"))

    with monkeypatch.context() as patch:
        patch.setattr(SqlAuthRepository, "revoke_account_credentials", fail)
        with pytest.raises(ApiError) as e:
            await recovery_call(sessions, "complete", a.token, NEW_PASSWORD)
        assert e.value.code == "auth_unavailable"
    async with sessions() as db:
        assert (
            await db.scalar(
                text(
                    "SELECT count(*) FROM auth_tokens WHERE purpose='reset' AND consumed_at IS NULL AND revoked_at IS NULL"
                )
            )
            == 2
        )
    await call(sessions, "resolve", old.access_token)
    await call(sessions, "refresh", old.refresh_token)
    await call(sessions, "login", EMAIL, PASSWORD)
    await recovery_call(sessions, "complete", b.token, NEW_PASSWORD)


async def test_suspension_and_reactivation_cannot_restore_revoked_credentials(sessions):
    await register(sessions)
    old = await call(sessions, "login", EMAIL, PASSWORD)
    mail = await link(sessions)
    user = await call(sessions, "resolve", old.access_token)
    verification = generate_opaque_token()
    async with sessions.begin() as db:
        assert await VerificationStore(db).record_issued_token(user.id, EMAIL, verification)
    async with sessions.begin() as db:
        await SqlAuthRepository(db).revoke_account_credentials(user.id, datetime.now(UTC))
        await db.execute(text("UPDATE users SET suspended_at=now() WHERE id=:id"), {"id": user.id})
    async with sessions.begin() as db:
        await db.execute(text("UPDATE users SET suspended_at=NULL WHERE id=:id"), {"id": user.id})
        assert await VerificationStore(db).consume_and_verify(user.id, verification) == "invalid"
    with pytest.raises(ApiError):
        await call(sessions, "resolve", old.access_token)
    with pytest.raises(ApiError):
        await call(sessions, "refresh", old.refresh_token)
    with pytest.raises(ApiError):
        await recovery_call(sessions, "complete", mail.token, NEW_PASSWORD)
    await call(sessions, "login", EMAIL, PASSWORD)


@pytest.mark.parametrize("refresh_first", [True, False])
async def test_reset_serializes_with_refresh(sessions, monkeypatch, refresh_first):
    await register(sessions)
    old = await call(sessions, "login", EMAIL, PASSWORD)
    mail = await link(sessions)
    locked, competing = asyncio.Event(), asyncio.Event()
    first_method, second_method = (
        ("lock_refresh", "lock_user") if refresh_first else ("lock_user", "lock_refresh")
    )
    take_first = getattr(SqlAuthRepository, first_method)
    take_second = getattr(SqlAuthRepository, second_method)

    async def first(repo, arg):
        result = await take_first(repo, arg)
        locked.set()
        await asyncio.wait_for(competing.wait(), timeout=10)
        return result

    async def second(repo, arg):
        await asyncio.wait_for(locked.wait(), timeout=10)
        competing.set()
        return await take_second(repo, arg)

    with monkeypatch.context() as patch:
        patch.setattr(SqlAuthRepository, first_method, first)
        patch.setattr(SqlAuthRepository, second_method, second)
        reset, rotation = await asyncio.gather(
            recovery_call(sessions, "complete", mail.token, NEW_PASSWORD),
            call(sessions, "refresh", old.refresh_token),
            return_exceptions=True,
        )
    assert reset is None
    if refresh_first:
        assert isinstance(rotation, TokenPair)
        with pytest.raises(ApiError):
            await call(sessions, "refresh", rotation.refresh_token)
        with pytest.raises(ApiError):
            await call(sessions, "resolve", rotation.access_token)
    else:
        assert isinstance(rotation, ApiError) and rotation.status == 401
