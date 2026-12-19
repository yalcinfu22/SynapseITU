"""Moderation against the merged PostgreSQL board schema and stacked auth/admin drafts."""

import asyncio
import json
import os
import subprocess
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import pytest
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.admin.moderation import ModerationService
from app.admin.moderation_models import ReportCursor
from app.admin.moderation_storage import PostgresModeration
from app.admin.storage import AdminStore
from app.admin.user_service import UserManagementService
from app.auth.current_user import CurrentUser
from app.auth.lifecycle import AuthService
from app.auth.passwords import hash_password
from app.auth.storage import SqlAuthRepository
from app.auth.tokens import AccessTokenConfig, validate_access_token
from app.errors import ApiError
from app.notifications.events import ModerationEvent, parse_event

ROOT = Path(__file__).resolve().parents[3]
DRAFT = ROOT / "docs/database-design/drafts"
# #134 predates these merged migrations. Read the exact dev files without vendoring them.
MERGED_BOARDS = "68c0bff4aee9a9017a6e67401266e351fcc82391"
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
pytestmark = pytest.mark.skipif(
    os.getenv("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Requires disposable loopback PostgreSQL with pgvector",
)


@pytest.fixture(scope="module")
def board_schema():
    scripts = []
    for name in (
        "002_opportunity_requirements.up.sql",
        "003_boards_and_posts.up.sql",
        "004_votes_answers_memberships_reports.up.sql",
    ):
        path = Path("backend/migrations") / name
        if (ROOT / path).is_file():
            scripts.append((ROOT / path).read_text(encoding="utf-8"))
        else:
            scripts.append(
                subprocess.check_output(
                    ["git", "show", f"{MERGED_BOARDS}:{path.as_posix()}"], cwd=ROOT
                ).decode("utf-8")
            )
    return scripts


@pytest.fixture
async def moderation_db(board_schema):
    name = "synapseitu_test_moderation_" + uuid4().hex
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
                await conn.execute(
                    (ROOT / "backend/migrations/001_baseline.up.sql").read_text(encoding="utf-8")
                )
                for ddl in board_schema:
                    await conn.execute(ddl)
                for migration in ("auth-sessions", "admin-settings-audit", "delivery"):
                    await conn.execute((DRAFT / f"{migration}.up.sql").read_text(encoding="utf-8"))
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
                    "UPDATE users SET password_hash=$1,verified_at=now() WHERE id=$2", hashed, USER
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
                URL.create(
                    "postgresql+asyncpg",
                    database=name,
                    username=opts["user"],
                    password=opts["password"],
                    host=opts["host"],
                    port=opts["port"],
                ),
                hide_parameters=True,
            )
            try:
                yield async_sessionmaker(engine, expire_on_commit=False)
            finally:
                await engine.dispose()
        finally:
            await control.execute(f'DROP DATABASE "{name}"')
    finally:
        await control.close()


async def sql(sessions, statement):
    async with sessions.begin() as db:
        rows = await db.execute(text(statement))
        return rows.scalar() if rows.returns_rows else None


async def write_notice(db, topic, payload):
    """Exercise the injected writer's transaction against the shared outbox draft."""
    assert db.in_transaction() and topic == "moderation.outcome"
    event = parse_event(topic, payload)
    assert isinstance(event, ModerationEvent)
    key = f"moderation:{event.report_id}"
    await db.execute(
        text("""
            INSERT INTO outbox_events (event_key, topic, subject_id, fingerprint, payload)
            VALUES (:key, :topic, :subject, :key, CAST(:payload AS jsonb))
        """),
        {
            "key": key,
            "topic": topic,
            "subject": event.recipient_id,
            "payload": event.model_dump_json(),
        },
    )


def email(actor):
    return "first@example.test" if actor == AUTHOR else f"mod-{actor.id.int}@example.test"


async def access(sessions, actor=ADMIN):
    async with sessions() as db:
        pair = await AuthService(SqlAuthRepository(db), CONFIG).login(email(actor), PASSWORD)
        return pair.access_token


async def resolve(sessions, token, report_id, action, actor=ADMIN, *, writer=write_notice):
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
        assert await sql(db, "SELECT event_key FROM outbox_events") == f"moderation:{REPORT}"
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
    token = await access(db)
    await sql(db, "ALTER TABLE outbox_events ADD CHECK (topic <> 'moderation.outcome')")
    with pytest.raises(ApiError) as failure:
        await resolve(db, token, REPORT, "hide")
    assert failure.value.code == "moderation_unavailable"
    assert failure.value.__context__ is None
    assert await sql(db, "SELECT count(*) FROM admin_audit_events") == 0
    assert await sql(db, f"SELECT status FROM reports WHERE id='{REPORT}'") == "open"
    assert await sql(db, f"SELECT visibility FROM posts WHERE id='{REPLY}'") == "visible"
    await resolve(db, token, REPORT, "dismiss")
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
