"""Exercise account erasure on disposable PostgreSQL with merged module schemas."""

import asyncio
import json
import re
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import asyncpg
import pytest
from httpx import ASGITransport, AsyncClient, MockTransport, ReadError, Response
from postgres import alembic, drop_database, new_database, requires_postgres, url
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from test_cv_summary_runtime_integration import synthetic_pdf

from app.ai import AISettings
from app.auth.browser import CookieTransport
from app.auth.current_user import CurrentUser
from app.auth.deletion import AccountDeletion, SqlAccountDeletion, account_deletion_router
from app.auth.lifecycle import AuthService
from app.auth.passwords import hash_password
from app.auth.runtime import AuthSettings
from app.auth.storage import SqlAuthRepository
from app.auth.tokens import AccessTokenConfig
from app.credits.erasure import prepare_credit_erasure
from app.credits.ledger import Transfer, post_transfer, user_account
from app.credits.profile_runtime import bind_profile_reward
from app.cv_summary.local_backend import LOCAL_CV_BASE_URL
from app.cv_summary.runtime import CvSummaryConfig
from app.errors import ApiError
from app.main import create_app
from app.outbox import (
    PostgresOutbox,
    enqueue_file_erasure,
    enqueue_notification,
    enqueue_verification,
)
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.cv_erasure import read_cv_erasure_obligations
from app.profiles.cv_storage import STORAGE_ID_FILENAME, LocalPrivateCvStorage
from app.profiles.runtime_config import ProfileRuntimeConfig

ROOT = Path(__file__).resolve().parents[3]
DRAFT = ROOT / "backend/migrations/drafts"
STUDENT = CurrentUser(UUID(int=100), "student", True)
OWNER = UUID(int=101)
INSTITUTION = UUID(int=102)
OPPORTUNITY = UUID(int=103)
APPLICATION = UUID(int=104)
POST = UUID(int=105)
EMAIL = "deletion@example.test"
PASSWORD = "synthetic deletion password"
CONFIG = AccessTokenConfig(b"D" * 32, "deletion-test", "deletion-test")

pytestmark = requires_postgres


@pytest.fixture
async def erasure_sessions():
    name = new_database(None)
    try:
        alembic(name, "upgrade", "head")
        database_url = url(name)
        conn = await asyncpg.connect(database_url)
        try:
            await seed(conn)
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
    conversation = uuid4()
    await conn.execute(
        "INSERT INTO conversations(id,student_id) VALUES ($1,$2)", conversation, STUDENT.id
    )
    await conn.execute(
        "INSERT INTO chat_messages(conversation_id,role,text) VALUES ($1,'user','Private question')",
        conversation,
    )
    await conn.execute(
        """INSERT INTO chat_turn_receipts
           (student_id,request_id,conversation_id,question,result)
           VALUES ($1,$2,$3,'Private question','{}'::jsonb)""",
        STUDENT.id,
        uuid4(),
        conversation,
    )


async def login(sessions, actor):
    assert actor.id == STUDENT.id
    async with sessions() as db:
        return await AuthService(SqlAuthRepository(db), CONFIG).login(EMAIL, PASSWORD)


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
    export_id = uuid4()
    running_export_id = uuid4()
    async with sessions.begin() as db:
        await enqueue_verification(db, STUDENT.id)
        await db.execute(
            text("""INSERT INTO data_export_jobs
                (id,user_id,state,filename,content,finished_at,expires_at)
                VALUES (:id,:uid,'ready','data.zip',:content,now(),now()+interval '1 day')"""),
            {"id": export_id, "uid": STUDENT.id, "content": b"synthetic zip"},
        )
        await db.execute(
            text("""INSERT INTO data_export_jobs (id,user_id,claim_id,attempt_count)
                    VALUES (:id,:uid,:claim,1)"""),
            {"id": running_export_id, "uid": STUDENT.id, "claim": uuid4()},
        )
        await enqueue_notification(
            db,
            "data_export.finished",
            json.dumps(
                {"recipient_id": str(STUDENT.id), "job_id": str(export_id), "outcome": "ready"}
            ),
        )
        await db.execute(
            text("""
            INSERT INTO notification_preferences(user_id,event_type,enabled) VALUES (:id,'answers',false)
        """),
            {"id": STUDENT.id},
        )

    async def prepare(db, uid):
        assert db.in_transaction() and uid == STUDENT.id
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
            ("conversations", "student_id"),
            ("chat_turn_receipts", "student_id"),
            ("applications", "student_id"),
            ("interest_requests", "student_id"),
            ("data_export_jobs", "user_id"),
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
        assert await db.scalar(
            text("""SELECT payload IS NULL AND subject_id IS NULL
                          AND outcome='recipient_unavailable'
                    FROM outbox_events WHERE topic='data_export.finished'""")
        )
        assert await db.scalar(text("SELECT object_id FROM account_erasure_files")) == object_id

    async with sessions() as db:
        assert await db.scalar(text("SELECT count(*) FROM application_events")) == 0
        assert await db.scalar(text("SELECT count(*) FROM chat_messages")) == 0
        assert await db.scalar(text("SELECT count(*) FROM post_embeddings")) == 1
        post = (
            await db.execute(text("SELECT author_id, body, search_document::text FROM posts"))
        ).one()
        assert post.author_id is None and post.body == "Private body"
        assert "privat" in post[2]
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
            await enqueue_verification(db, actor.id)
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
        connection = await db.connection()
        raw = await connection.get_raw_connection()
        await raw.driver_connection.execute(
            (DRAFT / "account-erasure.up.sql").read_text(encoding="utf-8")
        )
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_log")) == 0
        await enqueue_file_erasure(db, uuid4())
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_files")) == 1


async def test_deletion_against_live_profile_cv_summary_and_credit_runtime(
    erasure_sessions, tmp_path, monkeypatch
):
    sessions = erasure_sessions
    storage_id, staged, exhausted = (uuid4() for _ in range(3))
    root = tmp_path / "private-cvs"
    root.mkdir(mode=0o700)
    (root / STORAGE_ID_FILENAME).write_text(str(storage_id), encoding="ascii")
    storage = LocalPrivateCvStorage(root, expected_storage_id=storage_id)
    for key in (staged, exhausted):
        storage.store(key, b"%PDF-1.7 synthetic")
    async with sessions.begin() as db:
        await db.execute(
            text("""
                INSERT INTO app_settings(key,value,updated_at)
                VALUES ('ai_feature.cv_summary','true',now())
            """)
        )
        await db.execute(
            text("""
                INSERT INTO cv_file_intents(storage_key,owner_id,purpose,due_at,failed_attempts)
                VALUES (:staged,:uid,'staged_upload',now(),0),
                       (:exhausted,:uid,'retired_document',now(),4)
            """),
            {"staged": staged, "exhausted": exhausted, "uid": STUDENT.id},
        )
        connection = (await (await db.connection()).get_raw_connection()).driver_connection
        account = await user_account(connection, STUDENT.id)
        award = Transfer("opaque-award", "verified_post", "treasury", account, 5)
        assert await post_transfer(connection, award)
        assert await post_transfer(
            connection, Transfer("opaque-charge", "cv_charge", account, "treasury", 5)
        )
        entries = (
            await db.execute(text("SELECT * FROM credit_entries ORDER BY event_key,account_key"))
        ).all()

    dispatched, release_provider = asyncio.Event(), asyncio.Event()
    provider_calls = 0

    async def provider(request):
        nonlocal provider_calls
        assert str(request.url) == LOCAL_CV_BASE_URL + "/chat/completions"
        assert json.loads(request.content)["messages"][-1]["content"] == "Skills: Python"
        provider_calls += 1
        if provider_calls == 1:
            return Response(
                200,
                json={
                    "choices": [{"message": {"content": '{"skills":["Python"],"interests":[]}'}}]
                },
            )
        assert provider_calls == 2
        dispatched.set()
        await release_provider.wait()
        # A lost response leaves a real dispatch receipt for authorized reconciliation.
        raise ReadError("Synthetic lost provider response", request=request)

    consent = CvConsentPolicy(revision="account-erasure-acceptance", external_services=())
    profile_config = ProfileRuntimeConfig(
        database_url=sessions.kw["bind"].url,
        storage_root=root,
        storage_id=storage_id,
        consent_policy=consent,
    )
    summary_config = CvSummaryConfig(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL, llm_timeout_s=30),
        transport=MockTransport(provider),
    )

    async def upload(client, headers):
        response = await client.post(
            "/profiles/me/cv",
            headers=headers,
            files={"file": ("synthetic.pdf", synthetic_pdf(), "application/pdf")},
            data={"accepted": "true", "consent_version": consent.version},
        )
        assert response.status_code == 201, response.text
        async with sessions() as db:
            return await db.scalar(
                text("SELECT storage_key FROM cv_documents WHERE id=:id"),
                {"id": UUID(response.json()["id"])},
            )

    async def prepare(db, uid):
        await prepare_credit_erasure(db, uid)
        return ()

    async def confirm_in_app(db, _uid):
        assert db.in_transaction()

    origin = "https://deletion.example"
    browser = {"Origin": origin, "X-Synapse-Request": "browser"}
    transport = CookieTransport(origin)
    mailer = AsyncMock()
    monkeypatch.setattr("app.auth.runtime.deliver_reset_mails", AsyncMock())
    with pytest.raises(ValueError, match="Account deletion requires"):
        create_app(
            database_url=profile_config.database_url.render_as_string(hide_password=False),
            auth=AuthSettings(CONFIG, transport, reset_delivery_key=b"r" * 32),
            profile_config=profile_config,
            account_deletion_enabled=True,
        )
    app = create_app(
        database_url=profile_config.database_url.render_as_string(hide_password=False),
        auth=AuthSettings(CONFIG, transport, reset_delivery_key=b"r" * 32),
        mailer=mailer,
        profile_config=profile_config,
        profile_reward_factory=bind_profile_reward,
        cv_summary_config=summary_config,
        run_profile_workers=False,
    )
    assert "/auth/account-deletions" not in app.openapi()["paths"]
    app.include_router(
        account_deletion_router(
            sessions, CONFIG, transport, prepare, confirm_in_app, enqueue_file_erasure
        )
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url=origin) as client,
    ):
        credentials = {"email": EMAIL, "password": PASSWORD}
        signed_in = await client.post("/auth/sessions", json=credentials, headers=browser)
        assert signed_in.status_code == 201
        session = signed_in.json()
        refresh_cookie = client.cookies.get(transport.cookie_name)
        assert refresh_cookie
        bearer = {"Authorization": "Bearer " + session["access_token"], **browser}
        reset = await client.post("/auth/password-resets", json={"email": EMAIL}, headers=browser)
        assert reset.status_code == 202
        async with sessions() as db:
            assert await db.scalar(text("SELECT count(*) FROM password_reset_jobs")) == 1
            assert (
                await db.scalar(text("SELECT count(*) FROM auth_tokens WHERE purpose='reset'")) == 1
            )

        profile = await client.patch("/profiles/me", json={"skills": ["Python"]}, headers=bearer)
        assert profile.status_code == 200, profile.text
        assert profile.json()["skills"] == ["Python"]
        assert not profile.json()["completeness"]["qualifies_for_reward"]
        retired = await upload(client, bearer)
        runtime = app.state.profile_runtime
        assert runtime.summary_worker is not None
        assert await runtime.summary_worker.run_once() == "ready"
        summary = await client.get("/profiles/me/cv/summary", headers=bearer)
        assert summary.json() == {
            "status": "ready",
            "summary": {
                "skills": ["Python"],
                "interests": [],
                "highlights": None,
                "inferred_interests": [],
            },
        }
        ready_summaries = app.state.ai_search_service.summaries
        assert json.loads(await ready_summaries.text(str(STUDENT.id))) == summary.json()["summary"]

        active = await upload(client, bearer)
        assert active != retired and await ready_summaries.text(str(STUDENT.id)) is None
        assert storage.read(active) == storage.read(retired) == synthetic_pdf()
        dispatch = asyncio.create_task(runtime.summary_worker.run_once())
        try:
            await asyncio.wait_for(dispatched.wait(), timeout=5)
            async with sessions.begin() as db:
                assert (
                    await read_cv_erasure_obligations(db, STUDENT.id)
                ).unresolved_dispatches == 1
            receipt = await client.post(
                "/auth/account-deletions",
                json={"confirmed": True, "password": PASSWORD},
                headers=bearer,
            )
        finally:
            release_provider.set()
            outcome = await asyncio.wait_for(dispatch, timeout=10)

        assert outcome == "stale" and provider_calls == 2
        assert await ready_summaries.text(str(STUDENT.id)) is None
        assert receipt.status_code == 202
        assert receipt.json() == {"status": "deletion_in_progress"}
        assert receipt.headers["cache-control"] == "no-store"
        assert client.cookies.get(transport.cookie_name) is None
        assert (await client.get("/auth/sessions/me", headers=bearer)).status_code == 401
        refreshed = await client.post(
            "/auth/sessions/refresh",
            headers={
                **browser,
                "X-Synapse-Session": session["session_id"],
                "Cookie": f"{transport.cookie_name}={refresh_cookie}",
            },
        )
        assert refreshed.status_code == 401
        assert await app.state.reset_delivery_worker.deliver_one()
        mailer.send.assert_not_awaited()
        assert (
            await client.post("/auth/sessions", json=credentials, headers=browser)
        ).status_code == 401

        async with sessions.begin() as db:
            cv = await read_cv_erasure_obligations(db, STUDENT.id)
            assert (
                cv.account_present,
                cv.current_documents,
                cv.outstanding_files,
                cv.exhausted_files,
                cv.unresolved_dispatches,
            ) == (False, 0, 4, 1, 1)
            assert await db.scalar(text("SELECT count(*) FROM student_profiles")) == 0
            assert await db.scalar(text("SELECT count(*) FROM password_reset_jobs")) == 0
            assert await db.scalar(text("SELECT count(*) FROM cv_summaries")) == 0
            assert await db.scalar(text("SELECT count(*) FROM account_erasure_files")) == 0
            connection = (await (await db.connection()).get_raw_connection()).driver_connection
            assert not await post_transfer(connection, award)
            assert (
                await db.execute(
                    text("SELECT * FROM credit_entries ORDER BY event_key,account_key")
                )
            ).all() == entries
            detached = await db.scalar(
                text("SELECT user_id IS NULL AND balance=0 FROM credit_accounts WHERE key=:key"),
                {"key": account},
            )
            assert detached is True

        assert [await runtime.cleanup_worker.run_once() for _ in range(4)] == [
            "deleted",
            "deleted",
            "deleted",
            "idle",
        ]
    for key in (active, retired, staged):
        with pytest.raises(FileNotFoundError):
            storage.read(key)
    assert storage.read(exhausted)
    async with sessions.begin() as db:
        cv = await read_cv_erasure_obligations(db, STUDENT.id)
        assert (cv.outstanding_files, cv.exhausted_files, cv.unresolved_dispatches) == (1, 1, 1)
        assert not cv.tracked_obligations_clear


async def test_shared_file_outbox_dispatch_and_exhaustion(erasure_sessions):
    sessions = erasure_sessions
    outbox = PostgresOutbox(sessions)
    completed, exhausted = uuid4(), uuid4()
    async with sessions.begin() as db:
        await enqueue_file_erasure(db, completed)

    async def remove(key):
        assert key == completed

    assert await outbox.process_file_erasure(remove)
    assert not await outbox.process_file_erasure(remove)
    async with sessions.begin() as db:
        assert await db.scalar(text("SELECT outcome FROM outbox_events")) == "handled"
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_files")) == 0
        await enqueue_file_erasure(db, exhausted)

    async def unavailable(key):
        assert key == exhausted
        raise OSError("Synthetic storage failure")

    for _ in range(4):
        assert await outbox.process_file_erasure(unavailable)
        async with sessions.begin() as db:
            await db.execute(
                text("UPDATE outbox_events SET available_at=now() WHERE outcome IS NULL")
            )
    assert not await outbox.process_file_erasure(unavailable)
    async with sessions.begin() as db:
        assert await db.scalar(text("SELECT object_id FROM account_erasure_files")) == exhausted
        assert (
            await db.scalar(text("SELECT outcome FROM outbox_events WHERE outcome='exhausted'"))
            == "exhausted"
        )


async def test_erasure_migration_preserves_existing_outbox_topics():
    name = new_database(None)
    try:
        alembic(name, "upgrade", "cv_summary_highlights")
        conn = await asyncpg.connect(url(name))
        try:
            definition = await conn.fetchval("""
                SELECT pg_get_constraintdef(oid) FROM pg_constraint
                WHERE conrelid = 'outbox_events'::regclass
                  AND conname = 'outbox_events_topic_check'
            """)
            assert definition is not None
            topics = tuple(re.findall(r"'([^']+)'::text", definition))
            assert topics and "data_export.finished" in topics

            async def insert_topic(prefix, topic):
                await conn.execute(
                    """INSERT INTO outbox_events
                       (event_key, topic, fingerprint, payload)
                       VALUES ($1, $2, 'synthetic', '{}'::jsonb)""",
                    f"{prefix}:{topic}",
                    topic,
                )

            async def snapshot():
                return await conn.fetch("SELECT * FROM outbox_events ORDER BY event_key")

            for topic in topics:
                await insert_topic("before", topic)
            before = await snapshot()

            async with conn.transaction():
                await conn.execute((DRAFT / "account-erasure.up.sql").read_text(encoding="utf-8"))

            assert await snapshot() == before

            for topic in topics:
                await insert_topic("upgraded", topic)
            upgraded = await snapshot()
            await insert_topic("erasure", "account.file_erasure")

            async with conn.transaction():
                await conn.execute((DRAFT / "account-erasure.down.sql").read_text(encoding="utf-8"))

            assert await snapshot() == upgraded

            for topic in topics:
                await insert_topic("downgraded", topic)

            with pytest.raises(asyncpg.CheckViolationError) as rejected:
                await insert_topic("rejected", "account.file_erasure")
            assert rejected.value.constraint_name == "outbox_events_topic_check"
            assert len(await snapshot()) == 3 * len(topics)
        finally:
            await conn.close()
    finally:
        drop_database(name)
