"""Runtime composition and PostgreSQL HTTP acceptance tests for FR-09 / N-05."""

import re
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID

import asyncpg
import pytest
from httpx import ASGITransport, AsyncClient
from postgres import alembic, drop_database, new_database, requires_postgres, url
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth.browser import CookieTransport
from app.auth.current_user import CurrentUser
from app.auth.passwords import hash_password
from app.auth.runtime import AuthSettings
from app.auth.tokens import AccessTokenConfig
from app.main import create_app
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.cv_storage import STORAGE_ID_FILENAME
from app.profiles.runtime_config import ProfileRuntimeConfig

STUDENT = CurrentUser(UUID(int=400), "student", True)
ADMIN = CurrentUser(UUID(int=401), "admin", True)
EMAIL = "runtime-student@example.test"
ADMIN_EMAIL = "runtime-admin@example.test"
PASSWORD = "synthetic runtime password"
SIGNING_KEY = b"S" * 32
RESET_KEY = b"R" * 32
DELETION_KEY = b"D" * 32
CONFIG = AccessTokenConfig(SIGNING_KEY, "runtime-test", "runtime-test")
ORIGIN = "https://runtime.example"
BROWSER = {"Origin": ORIGIN, "X-Synapse-Request": "browser"}

pytestmark = requires_postgres


def _profile_config(tmp_path: Path, database_url: str) -> ProfileRuntimeConfig:
    from uuid import uuid4

    storage_id = uuid4()
    root = tmp_path / "private-cvs"
    root.mkdir(mode=0o700, exist_ok=True)
    (root / STORAGE_ID_FILENAME).write_text(str(storage_id), encoding="ascii")
    return ProfileRuntimeConfig(
        database_url=make_url(database_url),
        storage_root=root,
        storage_id=storage_id,
        consent_policy=CvConsentPolicy(revision="runtime-acceptance", external_services=()),
    )


@pytest.fixture
async def runtime_env(tmp_path: Path):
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
                          ($3,$5,'Admin',$4,'admin',now())""",
                STUDENT.id,
                EMAIL,
                ADMIN.id,
                pw,
                ADMIN_EMAIL,
            )
            await conn.execute("INSERT INTO student_profiles(user_id) VALUES ($1)", STUDENT.id)
        finally:
            await conn.close()
        async_url = database_url.replace("postgresql://", "postgresql+asyncpg://", 1)
        profile_config = _profile_config(tmp_path, async_url)
        engine = create_async_engine(async_url, hide_parameters=True)
        try:
            yield async_url, profile_config, async_sessionmaker(engine, expire_on_commit=False)
        finally:
            await engine.dispose()
    finally:
        drop_database(name)


def test_auth_settings_reject_weak_or_reused_deletion_delivery_key():
    transport = CookieTransport(ORIGIN)
    for bad_key in (b"short", SIGNING_KEY, RESET_KEY):
        with pytest.raises(ValueError, match="separate deletion delivery key"):
            AuthSettings(
                CONFIG,
                transport,
                reset_delivery_key=RESET_KEY,
                deletion_delivery_key=bad_key,
            )


def test_create_app_fails_closed_when_deletion_requirements_missing(runtime_env):
    async_url, profile_config, _ = runtime_env
    transport = CookieTransport(ORIGIN)
    mailer = AsyncMock()
    auth_with_key = AuthSettings(
        CONFIG,
        transport,
        reset_delivery_key=RESET_KEY,
        deletion_delivery_key=DELETION_KEY,
    )
    auth_without_key = AuthSettings(CONFIG, transport, reset_delivery_key=RESET_KEY)

    # Default disabled mounts neither single-stage nor two-stage deletion routes.
    default_app = create_app(
        database_url=async_url,
        auth=auth_with_key,
        mailer=mailer,
        profile_config=profile_config,
        run_profile_workers=False,
    )
    paths = default_app.openapi()["paths"]
    assert "/auth/account-deletions" not in paths
    assert "/auth/account-deletions/requests" not in paths
    assert "/auth/account-deletions/confirm" not in paths

    # Each missing prerequisite fails closed at startup.
    for kwargs in [
        {
            "database_url": None,
            "auth": auth_with_key,
            "mailer": mailer,
            "profile_config": profile_config,
        },
        {
            "database_url": async_url,
            "auth": None,
            "mailer": mailer,
            "profile_config": profile_config,
        },
        {
            "database_url": async_url,
            "auth": auth_with_key,
            "mailer": None,
            "profile_config": profile_config,
        },
        {
            "database_url": async_url,
            "auth": auth_with_key,
            "mailer": mailer,
            "profile_config": None,
        },
        {
            "database_url": async_url,
            "auth": auth_without_key,
            "mailer": mailer,
            "profile_config": profile_config,
        },
    ]:
        with pytest.raises(ValueError, match="Account deletion requires"):
            create_app(account_deletion_enabled=True, run_profile_workers=False, **kwargs)


async def test_enabled_runtime_composition_mounts_only_two_stage_and_completes_erasure(runtime_env):
    async_url, profile_config, sessions = runtime_env
    transport = CookieTransport(ORIGIN)
    mailer = AsyncMock()
    auth = AuthSettings(
        CONFIG,
        transport,
        reset_delivery_key=RESET_KEY,
        deletion_delivery_key=DELETION_KEY,
    )
    app = create_app(
        database_url=async_url,
        auth=auth,
        mailer=mailer,
        profile_config=profile_config,
        account_deletion_enabled=True,
        run_profile_workers=False,
    )
    paths = app.openapi()["paths"]
    # Single-stage obsolete route is NOT mounted.
    assert "/auth/account-deletions" not in paths
    # Two-stage N-05 routes ARE mounted.
    assert "/auth/account-deletions/requests" in paths
    assert "/auth/account-deletions/confirm" in paths
    assert app.state.deletion_confirmation_worker is not None

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN) as client,
    ):
        # Administrator is excluded from self-service deletion.
        admin_login = await client.post(
            "/auth/sessions",
            json={"email": ADMIN_EMAIL, "password": PASSWORD},
            headers=BROWSER,
        )
        assert admin_login.status_code == 201
        admin_headers = {
            **BROWSER,
            "Authorization": f"Bearer {admin_login.json()['access_token']}",
        }
        admin_req = await client.post(
            "/auth/account-deletions/requests",
            json={"confirmed": True, "password": PASSWORD},
            headers=admin_headers,
        )
        assert admin_req.status_code == 409
        assert admin_req.json()["error"]["code"] == "deletion_blocked"

        # Student completes full two-stage deletion through composed runtime.
        student_login = await client.post(
            "/auth/sessions",
            json={"email": EMAIL, "password": PASSWORD},
            headers=BROWSER,
        )
        assert student_login.status_code == 201
        student_headers = {
            **BROWSER,
            "Authorization": f"Bearer {student_login.json()['access_token']}",
        }
        req = await client.post(
            "/auth/account-deletions/requests",
            json={"confirmed": True, "password": PASSWORD},
            headers=student_headers,
        )
        assert req.status_code == 202
        assert req.json() == {"status": "confirmation_sent"}
        assert req.headers["cache-control"] == "no-store"

        # Worker sends confirmation email strictly outside DB transactions.
        assert await app.state.deletion_confirmation_worker.deliver_one()
        body = mailer.send.await_args.args[2]
        match = re.search(r"#delete-token=([A-Za-z0-9_-]{43})", body)
        assert match is not None
        token = match.group(1)

        conf = await client.post(
            "/auth/account-deletions/confirm",
            json={"confirmed": True, "password": PASSWORD, "token": token},
            headers=student_headers,
        )
        assert conf.status_code == 201
        assert conf.json() == {"status": "deleted"}
        assert conf.headers["cache-control"] == "no-store"
        assert client.cookies.get(transport.cookie_name) is None

        # Session revoked and no personal data or delivery jobs remain.
        assert (await client.get("/auth/sessions/me", headers=student_headers)).status_code == 401
        async with sessions() as db:
            assert (
                await db.scalar(text("SELECT count(*) FROM users WHERE id=:u"), {"u": STUDENT.id})
                == 0
            )
            assert await db.scalar(text("SELECT count(*) FROM account_deletion_jobs")) == 0
            assert await db.scalar(text("SELECT count(*) FROM account_erasure_log")) == 1
