"""Disposable PostgreSQL tests for identity, session and administration tables."""

import asyncio
import os
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError

from app.admin.api import create_admin_router
from app.admin.models import AdminAuditEvent
from app.admin.service import AdminSettingsService, SettingsReader
from app.admin.storage import AdminStore
from app.admin.user_repository import UserChangeConflict
from app.admin.user_service import UserManagementService
from app.auth.api import service_factory
from app.auth.current_user import CurrentUser
from app.auth.lifecycle import DEFAULT_SESSION_POLICY, AuthService
from app.auth.passwords import hash_password
from app.auth.storage import SqlAuthRepository
from app.auth.tokens import AccessTokenConfig
from app.db import create_engine, session_factory
from app.errors import ApiError
from app.main import create_app

ROOT = Path(__file__).resolve().parents[3]
DRAFT = ROOT / "docs/database-design/drafts"
CONFIG = AccessTokenConfig(b"A" * 32, "test", "admin-test")
PASSWORD = "synthetic admin password"
ADMIN = CurrentUser(UUID(int=1), "admin", True)
SECOND = CurrentUser(UUID(int=2), "admin", True)
STUDENT = CurrentUser(UUID(int=3), "student", False)
pytestmark = pytest.mark.skipif(
    os.getenv("SYNAPSEITU_TEST_POSTGRES") != "1"
    and os.getenv("SYNAPSEITU_TEST_ADMIN_POSTGRES") != "1",
    reason="Requires opt-in disposable loopback PostgreSQL",
)


@pytest.fixture(scope="module")
def encoded():
    return hash_password(PASSWORD)


@pytest.fixture
async def sessions(encoded):
    options = dict(
        host="127.0.0.1",
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("POSTGRES_USER", "synapseitu"),
        password=os.getenv("POSTGRES_PASSWORD", "synapseitu-local"),
    )
    database = "synapseitu_test_admin_" + uuid4().hex
    control = await asyncpg.connect(database="postgres", **options)
    try:
        await control.execute(f'CREATE DATABASE "{database}" TEMPLATE template0')
        try:
            conn = await asyncpg.connect(database=database, **options)
            try:
                baseline = (ROOT / "backend/migrations/001_baseline.up.sql").read_text()
                identity = baseline[
                    baseline.index("CREATE TABLE institutions") : baseline.index(
                        "CREATE TABLE student_profiles"
                    )
                ]
                await conn.execute(identity)
                await conn.execute((DRAFT / "auth-sessions.up.sql").read_text())
                await conn.execute((DRAFT / "admin-settings-audit.up.sql").read_text())
                for actor in (ADMIN, SECOND, STUDENT):
                    await conn.execute(
                        "INSERT INTO users(id,name,email,password_hash,role) VALUES ($1,$2,$3,$4,$5)",
                        actor.id,
                        f"Test_{actor.id.int}%",
                        f"user{actor.id.int}@example.test",
                        encoded,
                        actor.role,
                    )
            finally:
                await conn.close()
            url = URL.create(
                "postgresql",
                username=options["user"],
                password=options["password"],
                host=options["host"],
                port=options["port"],
                database=database,
            )
            engine = create_engine(url.render_as_string(hide_password=False))
            try:
                yield session_factory(engine)
            finally:
                await engine.dispose()
            conn = await asyncpg.connect(database=database, **options)
            try:
                await conn.execute((DRAFT / "admin-settings-audit.down.sql").read_text())
                assert await conn.fetchval(
                    "SELECT to_regclass('admin_audit_events') IS NULL AND to_regclass('app_settings') IS NULL"
                )
            finally:
                await conn.close()
        finally:
            await control.execute(f'DROP DATABASE "{database}"')
    finally:
        await control.close()


async def login(sessions, user):
    async with sessions() as db:
        return await AuthService(SqlAuthRepository(db), CONFIG).login(
            f"user{user.id.int}@example.test", PASSWORD
        )


async def test_admin_http_and_audit_paging(sessions):
    async with sessions.begin() as db:
        await db.execute(text("UPDATE users SET name='Straße' WHERE id=:id"), {"id": STUDENT.id})
    app = create_app()
    app.include_router(create_admin_router(sessions))
    app.state.auth_service_factory = service_factory(sessions, CONFIG, DEFAULT_SESSION_POLICY)
    token = await login(sessions, ADMIN)
    headers = {"Authorization": "Bearer " + token.access_token}
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://example.test", headers=headers
    ) as client:
        assert (await client.get("/admin/settings")).status_code == 200
        for value in ("7", True, -1, 2_147_483_648):
            assert (
                await client.patch("/admin/settings/monthly_limit", json={"value": value})
            ).status_code == 422
        assert (await client.get("/admin/audit-events")).json() == {"items": []}
        assert (
            await client.patch("/admin/settings/monthly_limit", json={"value": 7})
        ).status_code == 200
        assert (
            await client.patch("/admin/settings/ai_feature.cv_adaptor", json={"value": True})
        ).status_code == 200
        async with sessions() as db:
            reader = SettingsReader(AdminStore(db))
            assert (await reader.credit_parameters()).monthly_limit == 7
            assert await reader.is_on("cv_adaptor")
        events = "/admin/audit-events"
        params = {"action": "settings.update", "admin_id": str(ADMIN.id), "limit": 1}
        (first,) = (await client.get(events, params=params)).json()["items"]
        (second,) = (await client.get(events, params=params | {"before": first["id"]})).json()[
            "items"
        ]
        assert first["target_ref"] == "ai_feature.cv_adaptor"
        assert second["target_ref"] == "monthly_limit"
        assert (await client.get(events + "/" + first["id"])).json() == first
        assert (await client.get(events, params={"target_ref": "missing"})).json() == {"items": []}
        assert (
            await client.get(events, params={"since": "2026-01-01T10:00:00"})
        ).status_code == 422
        assert (await client.get(events, params={"until": "2000-01-01T00:00:00Z"})).json() == {
            "items": []
        }
        assert (await client.get("/admin/users", params={"search": "_2%", "role": "admin"})).json()[
            "items"
        ][0]["id"] == str(SECOND.id)
        items = (
            await client.get("/admin/users", params={"after": str(ADMIN.id), "limit": 1})
        ).json()["items"]
        assert [u["id"] for u in items] == [str(SECOND.id)]
        assert "password_hash" not in items[0]
        matching = await client.get("/admin/users", params={"search": "Straße"})
        assert [u["id"] for u in matching.json()["items"]] == [str(STUDENT.id)]
        route = f"/admin/users/{SECOND.id}/role"
        assert (
            await client.patch(route, json={"role": "owner", "confirmed": False})
        ).status_code == 422
        assert (await client.patch(route, json={"role": "owner", "confirmed": True})).json()[
            "role"
        ] == "owner"
    for statement in (
        "UPDATE admin_audit_events SET action='changed'",
        "DELETE FROM admin_audit_events",
        "TRUNCATE admin_audit_events",
    ):
        with pytest.raises(DBAPIError):
            async with sessions.begin() as db:
                await db.execute(text(statement))
    async with sessions() as db:
        assert await db.scalar(text("SELECT count(*) FROM admin_audit_events")) == 3


async def test_concurrent_cross_demotion(sessions):
    barrier = asyncio.Barrier(2)

    async def demote(actor, target):
        async with sessions() as db:
            await barrier.wait()
            return await UserManagementService(AdminStore(db)).change_role(
                actor, target.id, "owner", confirmed=True
            )

    results = await asyncio.wait_for(
        asyncio.gather(demote(ADMIN, SECOND), demote(SECOND, ADMIN), return_exceptions=True), 10
    )
    assert [r.status for r in results if isinstance(r, ApiError)] == [403]
    async with sessions() as db:
        assert (
            await db.scalar(
                text("SELECT count(*) FROM users WHERE role='admin' AND suspended_at IS NULL")
            )
            == 1
        )
        assert await db.scalar(text("SELECT count(*) FROM admin_audit_events")) == 1


async def test_last_admin_and_stale_admin_settings(sessions):

    async with sessions.begin() as db:
        await db.execute(text("UPDATE users SET role='student' WHERE id=:id"), {"id": SECOND.id})
    async with sessions() as db:
        store = AdminStore(db)
        admin = await store.get_user(ADMIN.id)
        event = AdminAuditEvent(
            admin.id, str(admin.id), datetime.now(UTC), "user.role_changed", "user"
        )
        with pytest.raises(UserChangeConflict, match="last_active_admin"):
            await store.update_with_audit(admin, replace(admin, role="owner"), event)
        with pytest.raises(ApiError) as denied:
            await AdminSettingsService(store).set_setting(SECOND, "monthly_limit", 0)
        assert denied.value.status == 403
        assert await db.scalar(text("SELECT count(*) FROM admin_audit_events")) == 0
        assert await db.scalar(text("SELECT count(*) FROM app_settings")) == 0


async def test_suspension_rollback_then_reactivation(sessions):
    token = await login(sessions, STUDENT)
    async with sessions.begin() as db:
        await db.execute(
            text("ALTER TABLE admin_audit_events ADD CONSTRAINT test_reject_audit CHECK (false)")
        )
    async with sessions() as db:
        store = AdminStore(db)
        users = UserManagementService(store)
        auth = AuthService(SqlAuthRepository(db), CONFIG)
        with pytest.raises(ApiError) as failed:
            await users.suspend(ADMIN, STUDENT.id, confirmed=True)
        assert failed.value.status == 503
        assert not (await store.get_user(STUDENT.id)).suspended
        await auth.resolve(token.access_token)
        with pytest.raises(ApiError) as failed:
            await AdminSettingsService(store).set_setting(ADMIN, "monthly_limit", 2)
        assert failed.value.status == 503 and await store.read_settings(["monthly_limit"]) == {}
        async with db.begin():
            await db.execute(
                text("ALTER TABLE admin_audit_events DROP CONSTRAINT test_reject_audit")
            )
        await users.suspend(ADMIN, STUDENT.id, confirmed=True)
        await users.reactivate(ADMIN, STUDENT.id, confirmed=True)
        for operation, credential in [
            (auth.resolve, token.access_token),
            (auth.refresh, token.refresh_token),
        ]:
            with pytest.raises(ApiError) as denied:
                await operation(credential)
            assert denied.value.status == 401
        assert not (await store.get_user(STUDENT.id)).suspended
        assert await db.scalar(text("SELECT count(*) FROM admin_audit_events")) == 2


async def test_credit_snapshot_matches_pr88(sessions):
    credits = pytest.importorskip(
        "app.credits.service", reason="Requires the actual credit consumer from #88"
    )
    async with sessions() as db:
        store = AdminStore(db)
        consumer = credits.PostgresCredits(pool=None, policy_reader=SettingsReader(store))
        current = await consumer.settings()
        assert current.monthly_limit == 10 and current.cv_adaptor_enabled is False
        settings = AdminSettingsService(store)
        await settings.set_setting(ADMIN, "monthly_limit", 2_147_483_647)
        await settings.set_setting(ADMIN, "extra_cv_adaptor_run_cost", 0)
        await settings.set_setting(ADMIN, "ai_feature.cv_adaptor", True)
        policy = await consumer.allowance_policy()
        assert (
            policy.monthly_limit,
            policy.extra_cv_adaptor_run_cost,
            policy.cv_adaptor_enabled,
        ) == (2_147_483_647, 0, True)
        await settings.set_setting(ADMIN, "ai_feature.cv_adaptor", False)
        assert not (await consumer.allowance_policy()).cv_adaptor_enabled


async def test_stale_target_preserves_committed_state(sessions):
    async with sessions() as db:
        store = AdminStore(db)
        previous = await store.get_user(STUDENT.id)
        await UserManagementService(store).change_role(ADMIN, STUDENT.id, "owner", confirmed=True)
        event = AdminAuditEvent(
            ADMIN.id, str(STUDENT.id), datetime.now(UTC), "user.suspended", "user"
        )
        with pytest.raises(UserChangeConflict, match="target_changed"):
            await store.update_with_audit(previous, replace(previous, suspended=True), event)
        current = await store.get_user(STUDENT.id)
        assert current.role == "owner" and not current.suspended
        assert await db.scalar(text("SELECT count(*) FROM admin_audit_events")) == 1


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("ai_feature.ai_search", "1"),
        ("unknown", "true"),
        ("minimum_question_boost", "0"),
        ("monthly_limit", "2147483648"),
    ],
)
async def test_settings_schema_rejects_invalid_direct_write(sessions, key, value):
    async with sessions() as db:
        with pytest.raises(DBAPIError):
            async with db.begin():
                await db.execute(
                    text(
                        "INSERT INTO app_settings (key,value,updated_at) VALUES (:key,CAST(:value AS jsonb),now())"
                    ),
                    {"key": key, "value": value},
                )
        assert await db.scalar(text("SELECT count(*) FROM app_settings")) == 0
