"""Moderation against the current Alembic migrations."""

import asyncio
import json
from uuid import UUID, uuid4

import asyncpg
import pytest
from httpx import ASGITransport, AsyncClient
from postgres import alembic, drop_database, new_database, requires_postgres, url
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.admin.moderation import ModerationService
from app.admin.moderation_models import ReportCursor
from app.admin.moderation_storage import PostgresModeration
from app.admin.storage import AdminStore
from app.admin.user_service import UserManagementService
from app.auth.browser import CookieTransport
from app.auth.current_user import CurrentUser
from app.auth.lifecycle import AuthService
from app.auth.passwords import hash_password
from app.auth.runtime import AuthSettings
from app.auth.storage import SqlAuthRepository
from app.auth.tokens import AccessTokenConfig, validate_access_token
from app.errors import ApiError
from app.main import create_app
from app.outbox import enqueue_notification

CONFIG = AccessTokenConfig(b"M" * 32, "moderation-test", "moderation-test")
PASSWORD = "synthetic moderation password"
USER = UUID(int=101)
OTHER = UUID(int=102)
ADMIN = CurrentUser(UUID(int=301), "admin", True)
SECOND = CurrentUser(UUID(int=302), "admin", True)
AUTHOR = CurrentUser(USER, "student", True)
THREAD = UUID(int=303)
REPLY = UUID(int=304)
REPORT = UUID(int=305)
ACCOUNT_REPORT = UUID(int=306)
pytestmark = requires_postgres


@pytest.fixture
async def moderation_db():
    name = new_database(None)
    try:
        alembic(name, "upgrade", "head")
        database_url = url(name)
        conn = await asyncpg.connect(database_url)
        try:
            await conn.executemany(
                "INSERT INTO users(id,email,name,password_hash,role) VALUES ($1,$2,'Synthetic','unused','student')",
                [(USER, "first@example.test"), (OTHER, "second@example.test")],
            )
            hashed = hash_password(PASSWORD)
            for actor in (ADMIN, SECOND):
                await conn.execute(
                    "INSERT INTO users(id,name,email,password_hash,role,verified_at) "
                    "VALUES ($1,'Synthetic',$2,$3,'admin',now())",
                    actor.id,
                    email(actor),
                    hashed,
                )
            await conn.execute(
                "UPDATE users SET password_hash=$1,verified_at=now() WHERE id IN ($2,$3)",
                hashed,
                USER,
                OTHER,
            )
            board = await conn.fetchval("SELECT id FROM group_boards WHERE scope='general'")
            await conn.execute(
                "INSERT INTO posts(id,board_id,author_id,author_role,kind,title,body) "
                "VALUES ($1,$2,$3,'student','discussion','Synthetic thread','Synthetic root')",
                THREAD,
                board,
                OTHER,
            )
            await conn.execute(
                "INSERT INTO posts(id,board_id,author_id,author_role,parent_id,kind,body) "
                "VALUES ($1,$2,$3,'student',$4,'reply','Synthetic reply')",
                REPLY,
                board,
                USER,
                THREAD,
            )
            await conn.execute(
                "INSERT INTO reports(id,reporter_id,post_id,target_user_id,reason) VALUES "
                "($1,$2,$3,NULL,'Synthetic post reason'),($4,$2,NULL,$5,'Synthetic user reason')",
                REPORT,
                OTHER,
                REPLY,
                ACCOUNT_REPORT,
                USER,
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


async def sql(sessions, statement, **params):
    async with sessions.begin() as db:
        rows = await db.execute(text(statement), params)
        return rows.scalar() if rows.returns_rows else None


async def assert_resolution_has_no_effect(db, report_id):
    assert await sql(
        db,
        "SELECT status='open' AND resolved_at IS NULL FROM reports WHERE id=:id",
        id=report_id,
    )
    assert await sql(db, "SELECT visibility FROM posts WHERE id=:id", id=REPLY) == "visible"
    for table in ("admin_audit_events", "outbox_events", "notification_receipts", "notifications"):
        assert await sql(db, f"SELECT count(*) FROM {table}") == 0


def email(actor):
    if actor.id == USER:
        return "first@example.test"
    if actor.id == OTHER:
        return "second@example.test"
    return f"mod-{actor.id.int}@example.test"


async def access(sessions, actor=ADMIN):
    async with sessions() as db:
        pair = await AuthService(SqlAuthRepository(db), CONFIG).login(email(actor), PASSWORD)
        return pair.access_token


async def resolve(sessions, token, report_id, action, actor=ADMIN, *, writer=enqueue_notification):
    async with sessions() as db:
        return await ModerationService(
            PostgresModeration(db, validate_access_token(token, CONFIG), writer)
        ).resolve_report(actor, report_id, action)


async def test_deleted_post_retains_report_and_blocks_target_actions(moderation_db):
    sessions = moderation_db
    async with sessions.begin() as db:
        await db.execute(text("DELETE FROM posts WHERE id=:id"), {"id": REPLY})

    async with sessions() as db:
        details = await ModerationService(PostgresModeration(db)).get_report(ADMIN, REPORT)
    assert details.status == "open"
    assert details.report.post_id is None and details.report.target_user_id is None
    assert details.post is None and details.subject_id is None

    with pytest.raises(ApiError) as exc:
        await resolve(sessions, await access(sessions), REPORT, "warn")
    assert (exc.value.status, exc.value.code) == (409, "report_target_unavailable")
    assert await sql(sessions, "SELECT count(*) FROM admin_audit_events") == 0
    assert await sql(sessions, "SELECT count(*) FROM outbox_events") == 0


async def test_storage_page_reason_context_and_history(moderation_db):
    db = moderation_db
    async with db() as conn:
        service = ModerationService(PostgresModeration(conn))
        (first,) = await service.list_reports(ADMIN, limit=1)
        (second,) = await service.list_reports(
            ADMIN, after=ReportCursor(first.created_at, first.id)
        )
        assert {first.id, second.id} == {REPORT, ACCOUNT_REPORT}
        (user_report,) = await service.list_reports(ADMIN, target="user")
        assert user_report.id == ACCOUNT_REPORT
        detail = await service.get_report(ADMIN, REPORT)
        assert (detail.reason, detail.post.thread_title, detail.post.body, detail.subject_id) == (
            "Synthetic post reason",
            "Synthetic thread",
            "Synthetic reply",
            USER,
        )
    await resolve(db, await access(db), ACCOUNT_REPORT, "dismiss")
    async with db() as conn:
        service = ModerationService(PostgresModeration(conn))
        (entry,) = (await service.get_report(ADMIN, REPORT)).author_history
        assert (entry.action, entry.report_id) == ("moderation.dismiss", ACCOUNT_REPORT)
        (closed,) = await service.list_reports(ADMIN, status="dismissed")
        assert closed.id == ACCOUNT_REPORT


@pytest.mark.parametrize(
    ("action", "visibility", "notice"),
    [
        ("hide", "hidden", "post_hidden"),
        ("remove", "removed", None),
        ("warn", "visible", "user_warned"),
        ("suspend", "visible", None),
        ("dismiss", "visible", None),
    ],
)
async def test_action_and_outbox_intent_once(moderation_db, action, visibility, notice):
    db = moderation_db
    token = await access(db)
    old_access = await access(db, AUTHOR) if action == "suspend" else None
    result = await resolve(db, token, REPORT, action)
    assert result.status == ("dismissed" if action == "dismiss" else "resolved")
    assert await sql(db, f"SELECT visibility FROM posts WHERE id='{REPLY}'") == visibility
    assert (
        await sql(db, f"SELECT resolved_at FROM reports WHERE id='{REPORT}'") == result.resolved_at
    )
    assert (
        await sql(
            db,
            f"SELECT count(*) FROM admin_audit_events WHERE action='moderation.{action}' "
            f"AND target_ref='{REPORT}' AND admin_id='{ADMIN.id}'",
        )
        == 1
    )
    with pytest.raises(ApiError) as closed:
        await resolve(db, token, REPORT, action)
    assert closed.value.code == "report_closed"
    if notice is not None:
        payload = await sql(db, "SELECT payload::text FROM outbox_events")
        assert json.loads(payload) == {
            "recipient_id": str(USER),
            "report_id": str(REPORT),
            "outcome": notice,
        }
        assert await sql(db, "SELECT count(*) FROM outbox_events") == 1
        assert await sql(db, "SELECT subject_id FROM outbox_events") == USER
    else:
        assert not await sql(db, "SELECT count(*) FROM outbox_events")
    if old_access is not None:
        assert validate_access_token(old_access, CONFIG).user_id == USER
        assert await sql(
            db, f"SELECT revoked_at IS NOT NULL FROM auth_sessions WHERE user_id='{USER}'"
        )
        async with db() as conn:
            await UserManagementService(AdminStore(conn)).reactivate(ADMIN, USER, confirmed=True)
            with pytest.raises(ApiError):
                await AuthService(SqlAuthRepository(conn), CONFIG).resolve(old_access)


async def test_concurrent_conflicts_and_membership_invariant(moderation_db):
    db = moderation_db
    token, second = await asyncio.gather(access(db), access(db, SECOND))
    results = await asyncio.gather(
        resolve(db, token, REPORT, "warn"),
        resolve(db, second, REPORT, "hide", SECOND),
        return_exceptions=True,
    )
    assert [item.code for item in results if isinstance(item, ApiError)] == ["report_closed"]
    assert await sql(db, "SELECT count(*) FROM admin_audit_events") == 1
    assert await sql(db, "SELECT count(*) FROM outbox_events") == 1
    a, b = uuid4(), uuid4()
    await sql(
        db,
        f"INSERT INTO reports(id,target_user_id,reason) VALUES "
        f"('{a}','{ADMIN.id}','Synthetic A'),('{b}','{SECOND.id}','Synthetic B')",
    )
    results = await asyncio.gather(
        resolve(db, token, b, "suspend"),
        resolve(db, second, a, "suspend", SECOND),
        return_exceptions=True,
    )
    assert [item.code for item in results if isinstance(item, ApiError)] == ["forbidden"]
    assert (
        await sql(db, "SELECT count(*) FROM users WHERE role='admin' AND suspended_at IS NULL") == 1
    )


async def test_rolls_back_when_enqueue_fails_and_keeps_audit_immutable(moderation_db):
    db = moderation_db
    origin = "https://moderation.example"
    app = create_app(
        database_url=db.kw["bind"].url.render_as_string(hide_password=False),
        auth=AuthSettings(CONFIG, CookieTransport(origin)),
        moderation_enabled=True,
    )
    admin = {"Authorization": "Bearer " + await access(db)}
    await sql(db, "ALTER TABLE outbox_events ADD CHECK (topic <> 'moderation.outcome')")
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url=origin) as client,
    ):
        path = f"/admin/reports/{REPORT}/resolution"
        failed = await client.patch(path, headers=admin, json={"confirmed": True, "action": "hide"})
        assert failed.status_code == 503
        assert failed.json()["error"]["code"] == "moderation_unavailable"
        await assert_resolution_has_no_effect(db, REPORT)
        dismissed = await client.patch(
            path, headers=admin, json={"confirmed": True, "action": "dismiss"}
        )
        assert dismissed.status_code == 200
    with pytest.raises(DBAPIError):
        await sql(db, "UPDATE admin_audit_events SET details='{}'")


async def test_storage_rechecks_latest_jti_before_write(moderation_db):
    db = moderation_db
    async with db() as conn:
        service = AuthService(SqlAuthRepository(conn), CONFIG)
        first = await service.login(email(ADMIN), PASSWORD)
        current = await service.refresh(first.refresh_token)
    with pytest.raises(ApiError) as outdated:
        await resolve(db, first.access_token, REPORT, "dismiss")
    assert outdated.value.status == 401
    assert await sql(db, "SELECT count(*) FROM admin_audit_events") == 0
    assert (await resolve(db, current.access_token, REPORT, "dismiss")).status == "dismissed"


@pytest.mark.parametrize(("action", "detached"), [("hide", False), ("hide", True), ("warn", False)])
async def test_notice_actions_fail_closed_without_a_writer(moderation_db, action, detached):
    db = moderation_db
    if detached:
        await sql(db, f"UPDATE posts SET author_id=NULL WHERE id='{REPLY}'")
    with pytest.raises(ApiError) as failure:
        await resolve(db, await access(db), REPORT, action, writer=None)
    assert (failure.value.status, failure.value.code) == (503, "not_configured")
    assert await sql(db, f"SELECT status FROM reports WHERE id='{REPORT}'") == "open"
    assert await sql(db, f"SELECT visibility FROM posts WHERE id='{REPLY}'") == "visible"
    assert await sql(db, "SELECT count(*) FROM admin_audit_events") == 0
    assert await sql(db, "SELECT count(*) FROM outbox_events") == 0


@pytest.mark.parametrize(("action", "kind"), [("hide", "post_hidden"), ("warn", "user_warned")])
async def test_mounted_report_resolution_reaches_only_subject_inbox(moderation_db, action, kind):
    db = moderation_db
    await sql(db, f"DELETE FROM reports WHERE id='{REPORT}'")
    origin = "https://moderation.example"
    database_url = db.kw["bind"].url.render_as_string(hide_password=False)
    settings = AuthSettings(CONFIG, CookieTransport(origin))
    disabled = create_app(database_url=database_url, auth=settings)
    assert "/admin/reports" not in disabled.openapi()["paths"]
    assert "/admin/users" in disabled.openapi()["paths"]
    async with disabled.router.lifespan_context(disabled):
        pass

    app = create_app(database_url=database_url, auth=settings, moderation_enabled=True)
    routes = app.openapi()["paths"]
    assert {
        "/admin/reports",
        "/admin/users",
        "/admin/settings",
        "/admin/audit-events",
        "/notifications",
    } <= routes.keys()
    admin = {"Authorization": "Bearer " + await access(db)}
    subject = {"Authorization": "Bearer " + await access(db, AUTHOR)}
    reporter = {"Authorization": "Bearer " + await access(db, CurrentUser(OTHER, "student", True))}
    body = {"confirmed": True, "action": action}
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url=origin) as client,
    ):
        submitted = await client.post(
            f"/posts/{REPLY}/reports", json={"reason": "Synthetic report"}, headers=reporter
        )
        assert submitted.status_code == 201
        report_id = submitted.json()["id"]
        path = f"/admin/reports/{report_id}/resolution"
        queue = await client.get("/admin/reports", headers=admin)
        (reported_post,) = [item for item in queue.json()["items"] if item["id"] == report_id]
        assert "reporter_id" not in reported_post
        assert (await client.patch(path, json=body)).status_code == 401
        assert (await client.patch(path, json=body, headers=reporter)).status_code == 403
        assert (
            await client.patch(path, json={**body, "confirmed": False}, headers=admin)
        ).status_code == 422
        await assert_resolution_has_no_effect(db, UUID(report_id))
        assert (await client.patch(path, json=body, headers=admin)).status_code == 200
        assert (await client.patch(path, json=body, headers=admin)).status_code == 409

        async with asyncio.timeout(10):
            while True:
                response = await client.get("/notifications", headers=subject)
                assert response.status_code == 200
                if items := response.json()["items"]:
                    break
                await asyncio.sleep(0.1)
        (notice,) = items
        assert notice["kind"] == kind
        assert notice["target"] == {"kind": "moderation_outcome", "id": report_id}
        assert (await client.get("/notifications", headers=reporter)).json() == {"items": []}
        assert (await client.get("/notifications", headers=admin)).json() == {"items": []}
        assert (await client.get(f"/admin/reports/{report_id}", headers=subject)).status_code == 403
        assert (
            await client.put(f"/notifications/{notice['id']}/read", headers=reporter)
        ).status_code == 404
        assert (await client.get("/notifications/unread-count", headers=subject)).json() == {
            "count": 1
        }
        assert (
            await client.put(f"/notifications/{notice['id']}/read", headers=subject)
        ).status_code == 200

    assert await sql(db, "SELECT count(*) FROM admin_audit_events") == 1
    assert await sql(db, "SELECT count(*) FROM notification_receipts WHERE outcome='created'") == 1
    assert (
        await sql(
            db, "SELECT count(*) FROM outbox_events WHERE payload IS NULL AND subject_id IS NULL"
        )
        == 1
    )


async def test_enabled_runtime_requires_migrated_delivery_schema():
    name = new_database(None)
    try:
        with pytest.raises(ValueError, match="authentication and PostgreSQL"):
            create_app(moderation_enabled=True)
        app = create_app(
            database_url=url(name),
            auth=AuthSettings(CONFIG, CookieTransport("https://moderation.example")),
            moderation_enabled=True,
        )
        with pytest.raises(RuntimeError, match="delivery schema is unavailable"):
            async with app.router.lifespan_context(app):
                pytest.fail("Moderation started without the required schema")
    finally:
        drop_database(name)
