"""Exercise account erasure on disposable PostgreSQL with merged module schemas."""

import asyncio
import hashlib
import os
import subprocess
from dataclasses import replace
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import pytest
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth.current_user import CurrentUser
from app.auth.deletion import AccountDeletion, SqlAccountDeletion
from app.auth.lifecycle import AuthService
from app.auth.passwords import hash_password
from app.auth.storage import SqlAuthRepository
from app.auth.tokens import AccessTokenConfig
from app.errors import ApiError

ROOT = Path(__file__).resolve().parents[3]
DRAFT = ROOT / "docs/database-design/drafts"
DEV = "c4a1adec656d876a9c2fd28000c7dceb41ef72f7"
ADMIN_CORE = "83dc3d1c50c2d31896e6cf96d6343b14654f4901"
DELIVERY = "e0cf38cc0857f037af13ac65a8771d8a808d190e"
STUDENT = CurrentUser(UUID(int=100), "student", True)
OWNER = UUID(int=101)
INSTITUTION = UUID(int=102)
OPPORTUNITY = UUID(int=103)
APPLICATION = UUID(int=104)
POST = UUID(int=105)
EMAIL = "deletion@example.test"
PASSWORD = "synthetic deletion password"
CONFIG = AccessTokenConfig(b"D" * 32, "deletion-test", "deletion-test")

pytestmark = pytest.mark.skipif(
    os.getenv("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Requires disposable loopback PostgreSQL with pgvector",
)


def git_sql(ref, path):
    return subprocess.check_output(["git", "show", f"{ref}:{path}"], cwd=ROOT).decode("utf-8")


@pytest.fixture(scope="module")
def schema():
    merged = [
        git_sql(DEV, f"backend/migrations/{name}.up.sql")
        for name in (
            "001_baseline",
            "002_opportunity_requirements",
            "003_boards_and_posts",
            "004_votes_answers_memberships_reports",
            "005_applications",
            "006_interest_requests",
            "007_university_catalogue",
            "010_post_search",
        )
    ]
    return [
        *merged,
        git_sql(DELIVERY, "backend/migrations/011_notification_delivery.up.sql"),
        (DRAFT / "auth-sessions.up.sql").read_text(encoding="utf-8"),
        git_sql(ADMIN_CORE, "docs/database-design/drafts/admin-settings-audit.up.sql"),
        (DRAFT / "account-erasure.up.sql").read_text(encoding="utf-8"),
    ]


@pytest.fixture
async def erasure_sessions(schema):
    name = "synapseitu_test_erasure_" + uuid4().hex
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
                for ddl in schema:
                    await conn.execute(ddl)
                await seed(conn)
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


async def seed(conn):
    await conn.execute(
        """INSERT INTO users(id,email,name,password_hash,role,verified_at)
           VALUES ($1,$2,'Student',$3,'student',now()),
                  ($4,'owner@example.test','Owner','unused','owner',now())""",
        STUDENT.id,
        EMAIL,
        hash_password(PASSWORD),
        OWNER,
    )
    await conn.execute("INSERT INTO student_profiles(user_id) VALUES ($1)", STUDENT.id)
    await conn.execute("INSERT INTO institutions(id,name) VALUES ($1,'Synthetic')", INSTITUTION)
    await conn.execute(
        """INSERT INTO opportunities(id,owner_id,institution_id,title,description,deadline)
           VALUES ($1,$2,$3,'Opportunity','Description',now()+interval '1 day')""",
        OPPORTUNITY,
        OWNER,
        INSTITUTION,
    )
    await conn.execute(
        "INSERT INTO applications(id,opportunity_id,student_id) VALUES ($1,$2,$3)",
        APPLICATION,
        OPPORTUNITY,
        STUDENT.id,
    )
    await conn.execute(
        "INSERT INTO application_events(id,application_id,actor_id,new_status) VALUES ($1,$2,$3,'submitted')",
        uuid4(),
        APPLICATION,
        STUDENT.id,
    )
    await conn.execute(
        """INSERT INTO interest_requests(id,opportunity_id,student_id,owner_id,initiator,message)
           VALUES ($1,$2,$3,$4,'student','Private request')""",
        uuid4(),
        OPPORTUNITY,
        STUDENT.id,
        OWNER,
    )
    await conn.execute(
        """INSERT INTO posts(id,board_id,author_id,author_role,kind,title,body)
           SELECT $1,id,$2,'student','discussion','Post','Private body'
           FROM group_boards WHERE scope='general'""",
        POST,
        STUDENT.id,
    )
    await conn.execute(
        """INSERT INTO post_embeddings(post_id,embedding_model,content_hash,embedding)
           VALUES ($1,'synthetic','private',array_fill(1::real,ARRAY[1024])::vector)""",
        POST,
    )
    await conn.execute(
        "INSERT INTO notification_receipts VALUES ($1,'answer:test','created')", STUDENT.id
    )
    await conn.execute(
        """INSERT INTO notifications(id,recipient_id,event_key,kind,object_kind,object_id,created_at)
           VALUES ($1,$2,'answer:test','answer_created','post',$3,now())""",
        uuid4(),
        STUDENT.id,
        POST,
    )


async def login(sessions, actor):
    assert actor.id == STUDENT.id
    async with sessions() as db:
        return await AuthService(SqlAuthRepository(db), CONFIG).login(EMAIL, PASSWORD)


async def verification_intent(db, uid):
    await db.execute(
        text("""INSERT INTO outbox_events(event_key,topic,subject_id,fingerprint,payload)
                VALUES ('verify','auth.verification_requested',:id,'fixture',jsonb_build_object('user_id',CAST(:id AS uuid)))"""),
        {"id": uid},
    )


async def enqueue_file_erasure(db, object_id):
    """Test writer implementing the original opaque sidecar contract."""
    assert db.in_transaction()
    key = hashlib.sha256(f"account.file_erasure/{object_id}".encode()).hexdigest()
    await db.execute(
        text("""INSERT INTO outbox_events(event_key,topic,fingerprint,payload)
                VALUES (:key,'account.file_erasure',:key,'{}')"""),
        {"key": key},
    )
    await db.execute(
        text("INSERT INTO account_erasure_files(event_key,object_id) VALUES (:key,:id)"),
        {"key": key, "id": object_id},
    )


async def delete_test_account(sessions, actor, access, prepare):
    async def test_confirmation(db, _user):
        # This test adapter acknowledges the callback without contacting any delivery system.
        assert db.in_transaction()

    async with sessions() as db:
        store = SqlAccountDeletion(db, prepare, test_confirmation, enqueue_file_erasure)
        return await AccountDeletion(store, CONFIG).delete(actor, access, PASSWORD, confirmed=True)


async def test_account_erasure_cascades_and_scrubs_pending_intent(erasure_sessions):
    sessions = erasure_sessions
    pair = await login(sessions, STUDENT)
    another = await login(sessions, STUDENT)
    object_id = uuid4()
    async with sessions.begin() as db:
        await verification_intent(db, STUDENT.id)
        await db.execute(
            text("""
            INSERT INTO notification_preferences(user_id,event_type,enabled) VALUES (:id,'answers',false)
        """),
            {"id": STUDENT.id},
        )

    async def prepare(db, uid):
        assert db.in_transaction() and uid == STUDENT.id
        await db.execute(
            text("UPDATE posts SET title='Retained', body='Anonymized' WHERE id=:id"), {"id": POST}
        )
        await db.execute(text("DELETE FROM post_embeddings WHERE post_id=:id"), {"id": POST})
        return (object_id, object_id)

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
            ("notification_receipts", "recipient_id"),
            ("notifications", "recipient_id"),
            ("applications", "student_id"),
            ("interest_requests", "student_id"),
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

    async with sessions() as db:
        assert await db.scalar(text("SELECT count(*) FROM application_events")) == 0
        assert await db.scalar(text("SELECT count(*) FROM post_embeddings")) == 0
        post = (
            await db.execute(text("SELECT author_id, body, search_document::text FROM posts"))
        ).one()
        assert post.author_id is None and post.body == "Anonymized"
        assert "private" not in post[2]
        assert await db.scalar(text("SELECT owner_id FROM opportunities")) == OWNER
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_files")) == 1
        assert await db.scalar(
            text("""SELECT subject_id IS NULL AND payload = '{}'::jsonb
                    FROM outbox_events WHERE topic='account.file_erasure'""")
        )
    replacement_id = uuid4()
    async with sessions.begin() as db:
        await db.execute(
            text("""INSERT INTO users(id,email,name,password_hash,role,verified_at)
                    VALUES (:id,:email,'Replacement',:hash,'student',now())"""),
            {"id": replacement_id, "email": EMAIL, "hash": hash_password(PASSWORD)},
        )
    async with sessions() as db:
        auth = AuthService(SqlAuthRepository(db), CONFIG)
        assert (
            await auth.resolve((await auth.login(EMAIL, PASSWORD)).access_token)
        ).id == replacement_id
        for old in (pair.access_token, another.access_token):
            with pytest.raises(ApiError) as denied:
                await auth.resolve(old)
            assert denied.value.status == 401
        with pytest.raises(ApiError) as denied:
            await auth.refresh(another.refresh_token)
        assert denied.value.status == 401


@pytest.mark.parametrize(
    "blocker", ["audit", "owner", "dispatch", "policy", "confirmation", "writer"]
)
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
            await verification_intent(db, actor.id)
            await db.execute(text("UPDATE outbox_events SET dispatch_started=true"))
    pair = await login(sessions, actor)

    async def prepare(db, uid):
        assert blocker in {"policy", "confirmation", "writer"}
        await db.execute(text("DELETE FROM student_profiles WHERE user_id=:id"), {"id": uid})
        if blocker == "policy":
            raise ApiError(409, "deletion_blocked", "Account deletion needs further review.")
        return (uuid4(),)

    async def confirm(db, uid):
        assert db.in_transaction() and uid == actor.id
        if blocker == "confirmation":
            raise ApiError(409, "deletion_blocked", "Account deletion needs further review.")

    async def writer(db, object_id):
        assert blocker == "writer"
        await enqueue_file_erasure(db, object_id)
        raise OSError("private storage diagnostic")

    async with sessions() as db:
        store = SqlAccountDeletion(db, prepare, confirm, writer)
        with pytest.raises(ApiError) as failed:
            await AccountDeletion(store, CONFIG).delete(
                actor, pair.access_token, PASSWORD, confirmed=True
            )
        assert failed.value.status == (503 if blocker == "writer" else 409)
        assert failed.value.code == {
            "writer": "deletion_unavailable",
            "owner": "owner_has_opportunities",
        }.get(blocker, "deletion_blocked")
        assert failed.value.__context__ is None
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_files")) == 0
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


async def test_owner_fk_cannot_appear_after_ownership_check(erasure_sessions):
    sessions = erasure_sessions
    async with sessions.begin() as db:
        await db.execute(text("UPDATE users SET role='owner' WHERE id=:id"), {"id": STUDENT.id})
    actor = replace(STUDENT, role="owner")
    pair = await login(sessions, actor)
    checked = asyncio.Event()
    release = asyncio.Event()

    async def prepare(db, uid):
        assert db.in_transaction() and uid == actor.id
        checked.set()
        await release.wait()
        return ()

    deletion = asyncio.create_task(delete_test_account(sessions, actor, pair.access_token, prepare))
    try:
        await asyncio.wait_for(checked.wait(), timeout=5)
        with pytest.raises(DBAPIError) as blocked:
            async with sessions.begin() as db:
                await db.execute(text("SET LOCAL lock_timeout = '300ms'"))
                await db.execute(
                    text("""INSERT INTO opportunities(id,owner_id,institution_id,title,description,deadline)
                            VALUES (:id,:owner,:institution,'Late','Description',now()+interval '1 day')"""),
                    {"id": uuid4(), "owner": actor.id, "institution": INSTITUTION},
                )
        assert blocked.value.orig.sqlstate == "55P03"
    finally:
        release.set()
    assert await asyncio.wait_for(deletion, timeout=5) == "deleted"
    async with sessions() as db:
        assert await db.scalar(text("SELECT count(*) FROM opportunities")) == 1


async def test_erasure_downgrade_preserves_unresolved_file_jobs(erasure_sessions):
    sessions = erasure_sessions
    draft = (DRAFT / "account-erasure.down.sql").read_text(encoding="utf-8")
    object_id = uuid4()
    async with sessions.begin() as db:
        await enqueue_file_erasure(db, object_id)

    async def rollback_schema(db):
        connection = await db.connection()
        await db.execute(text("SELECT 1"))
        raw = await connection.get_raw_connection()
        await raw.driver_connection.execute(draft)

    with pytest.raises(asyncpg.RaiseError, match="requires reconciliation"):
        async with sessions.begin() as db:
            await rollback_schema(db)
    async with sessions.begin() as db:
        assert await db.scalar(text("SELECT object_id FROM account_erasure_files")) == object_id
        await db.execute(text("DELETE FROM account_erasure_files"))
        await rollback_schema(db)
    async with sessions.begin() as db:
        assert await db.scalar(text("SELECT to_regclass('account_erasure_files') IS NULL"))
        assert await db.scalar(text("SELECT count(*) FROM outbox_events")) == 0
