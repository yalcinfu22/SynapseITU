"""Real PostgreSQL integration tests for FR-09 prepare_account_erasure planner."""

import asyncio
import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import pytest
from postgres import alembic, drop_database, new_database, requires_postgres, url
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth.current_user import CurrentUser
from app.auth.deletion import AccountDeletion, SqlAccountDeletion
from app.auth.erasure import (
    PrivateStorageObligation,
    prepare_account_erasure,
)
from app.auth.lifecycle import AuthService
from app.auth.passwords import hash_password
from app.auth.storage import SqlAuthRepository
from app.auth.tokens import AccessTokenConfig
from app.credits.ledger import Transfer, post_transfer, user_account
from app.cv_summary.models import CvSummaryResult
from app.errors import ApiError
from app.outbox import enqueue_file_erasure, enqueue_notification, enqueue_verification
from app.profiles.cv_cleanup import CvCleanupWorker
from app.profiles.cv_db_repository import create_cv_transactions
from app.profiles.cv_erasure import read_cv_erasure_obligations
from app.profiles.cv_storage import STORAGE_ID_FILENAME, LocalPrivateCvStorage
from app.profiles.cv_summary_db_repository import SqlCvSummaryRepository
from app.profiles.cv_summary_repository import SummaryClaim
from app.profiles.db_repository import SqlProfileRepository
from app.profiles.models import ProfileData

STUDENT = CurrentUser(UUID(int=200), "student", True)
OTHER_STUDENT = CurrentUser(UUID(int=201), "student", True)
OWNER = UUID(int=202)
INSTITUTION = UUID(int=203)
OPPORTUNITY = UUID(int=204)
OTHER_OPPORTUNITY = UUID(int=205)
STUDENT_APP = UUID(int=206)
OTHER_APP = UUID(int=207)
POST = UUID(int=208)
REPORT_BY_STUDENT = UUID(int=209)
REPORT_OF_STUDENT = UUID(int=210)
CONSENT_HEX = hashlib.sha256(b"planner-test-consent").hexdigest()
DIGEST_HEX = hashlib.sha256(b"planner-test-digest").hexdigest()
EMAIL = "planner-student@example.test"
OTHER_EMAIL = "planner-other@example.test"
PASSWORD = "synthetic planner password"
CONFIG = AccessTokenConfig(b"P" * 32, "planner-test", "planner-test")

pytestmark = requires_postgres


@pytest.fixture
async def planner_sessions():
    name = new_database(None)
    try:
        alembic(name, "upgrade", "head")
        database_url = url(name)
        conn = await asyncpg.connect(database_url)
        try:
            await _seed(conn)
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


async def _seed(conn: asyncpg.Connection) -> None:
    pw_hash = hash_password(PASSWORD)
    await conn.execute(
        """INSERT INTO users(id,email,name,password_hash,role,verified_at)
           VALUES ($1,$2,'Student',$4,'student',now()),
                  ($3,$5,'Other Student',$4,'student',now()),
                  ($6,'planner-owner@example.test','Owner','unused','owner',now())""",
        STUDENT.id,
        EMAIL,
        OTHER_STUDENT.id,
        pw_hash,
        OTHER_EMAIL,
        OWNER,
    )
    await conn.execute(
        """INSERT INTO student_profiles(user_id,skills)
           VALUES ($1,'["Python"]'::jsonb), ($2,'["Rust"]'::jsonb)""",
        STUDENT.id,
        OTHER_STUDENT.id,
    )
    await conn.execute("INSERT INTO institutions(id,name) VALUES ($1,'Synthetic ITU')", INSTITUTION)
    await conn.execute(
        """INSERT INTO opportunities(id,owner_id,institution_id,title,description,deadline)
           VALUES ($1,$3,$4,'Opp A','Desc A',now()+interval '1 day'),
                  ($2,$3,$4,'Opp B','Desc B',now()+interval '2 days')""",
        OPPORTUNITY,
        OTHER_OPPORTUNITY,
        OWNER,
        INSTITUTION,
    )
    await conn.execute(
        """INSERT INTO applications(id,opportunity_id,student_id,status)
           VALUES ($1,$3,$5,'submitted'),
                  ($2,$4,$6,'under_review')""",
        STUDENT_APP,
        OTHER_APP,
        OPPORTUNITY,
        OTHER_OPPORTUNITY,
        STUDENT.id,
        OTHER_STUDENT.id,
    )
    # Departing student's own application history (cascades) and an event on
    # another student's application where the departing user acted (retained, SET NULL).
    await conn.execute(
        """INSERT INTO application_events(id,application_id,actor_id,previous_status,new_status)
           VALUES ($1,$2,$4,NULL,'submitted'),
                  ($3,$5,$4,'submitted','under_review')""",
        uuid4(),
        STUDENT_APP,
        uuid4(),
        STUDENT.id,
        OTHER_APP,
    )
    await conn.execute(
        """INSERT INTO interest_requests(id,opportunity_id,student_id,owner_id,initiator,message)
           VALUES ($1,$2,$3,$4,'student','Hello'),
                  ($5,$6,$7,$4,'student','Other hello')""",
        uuid4(),
        OPPORTUNITY,
        STUDENT.id,
        OWNER,
        uuid4(),
        OTHER_OPPORTUNITY,
        OTHER_STUDENT.id,
    )
    await conn.execute(
        """INSERT INTO posts(id,board_id,author_id,author_role,kind,title,body)
           SELECT $1,id,$2,'student','discussion','Retained Title','Retained Body'
           FROM group_boards WHERE scope='general'""",
        POST,
        STUDENT.id,
    )
    await conn.execute(
        """INSERT INTO post_votes(post_id,voter_id,value)
           VALUES ($1,$2,1), ($1,$3,1)""",
        POST,
        STUDENT.id,
        OTHER_STUDENT.id,
    )
    await conn.execute(
        """INSERT INTO memberships(id,user_id,institution_id,start_date)
           VALUES ($1,$2,$4,CURRENT_DATE), ($3,$5,$4,CURRENT_DATE)""",
        uuid4(),
        STUDENT.id,
        uuid4(),
        INSTITUTION,
        OTHER_STUDENT.id,
    )
    await conn.execute(
        """INSERT INTO hidden_opportunities(student_id,opportunity_id)
           VALUES ($1,$2), ($3,$4)""",
        STUDENT.id,
        OTHER_OPPORTUNITY,
        OTHER_STUDENT.id,
        OPPORTUNITY,
    )
    await conn.execute(
        """INSERT INTO reports(id,reporter_id,post_id,reason,status)
           VALUES ($1,$2,$3,'Synthetic post report','open')""",
        REPORT_BY_STUDENT,
        STUDENT.id,
        POST,
    )
    await conn.execute(
        """INSERT INTO reports(id,reporter_id,target_user_id,reason,status)
           VALUES ($1,$2,$3,'Synthetic user report','open')""",
        REPORT_OF_STUDENT,
        OTHER_STUDENT.id,
        STUDENT.id,
    )
    for uid in (STUDENT.id, OTHER_STUDENT.id):
        await conn.execute(
            "INSERT INTO notification_preferences(user_id,event_type,enabled) VALUES ($1,'answers',false)",
            uid,
        )
        await conn.execute(
            "INSERT INTO notification_receipts(recipient_id,event_key,outcome) VALUES ($1,'evt:1','created')",
            uid,
        )
        await conn.execute(
            """INSERT INTO notifications(id,recipient_id,event_key,kind,object_kind,object_id,created_at)
               VALUES ($1,$2,'evt:1','answer_created','post',$3,now())""",
            uuid4(),
            uid,
            POST,
        )
        await conn.execute(
            """INSERT INTO data_export_jobs
               (id,user_id,state,filename,content,finished_at,expires_at)
               VALUES ($1,$2,'ready','export.zip',$3,now(),now()+interval '1 day')""",
            uuid4(),
            uid,
            b"synthetic zip bytes",
        )


def _setup_cv_storage(tmp_path: Path) -> tuple[LocalPrivateCvStorage, UUID]:
    storage_id = uuid4()
    root = tmp_path / "private-cvs"
    root.mkdir(mode=0o700)
    (root / STORAGE_ID_FILENAME).write_text(str(storage_id), encoding="ascii")
    return LocalPrivateCvStorage(root, expected_storage_id=storage_id), storage_id


async def _login(sessions, email: str = EMAIL):
    async with sessions() as db:
        return await AuthService(SqlAuthRepository(db), CONFIG).login(email, PASSWORD)


async def _delete_with_planner(sessions, actor, access, *, prepare=prepare_account_erasure):
    async def test_confirmation(db, _uid):
        # Stub only for transaction-planner tests; N-05 confirmation is separate.
        assert db.in_transaction()

    async with sessions() as db:
        store = SqlAccountDeletion(db, prepare, test_confirmation, enqueue_file_erasure)
        return await AccountDeletion(store, CONFIG).delete(actor, access, PASSWORD, confirmed=True)


async def _insert_cv(db, user_id: UUID, *, storage_key: UUID | None = None) -> tuple[UUID, UUID]:
    doc_id = uuid4()
    key = storage_key or uuid4()
    await db.execute(
        text("""
            INSERT INTO cv_documents
                (id,user_id,storage_key,size_bytes,consent_version,consented_at,uploaded_at)
            VALUES (:id,:uid,:key,128,:consent,now(),now())
        """),
        {"id": doc_id, "uid": user_id, "key": key, "consent": CONSENT_HEX},
    )
    await db.execute(
        text(
            "INSERT INTO cv_summaries(cv_document_id,status,summary) VALUES (:doc,'pending',NULL)"
        ),
        {"doc": doc_id},
    )
    return doc_id, key


async def test_planner_erases_student_preserves_history_and_isolates_other_user(
    planner_sessions, tmp_path
):
    sessions = planner_sessions
    storage, _ = _setup_cv_storage(tmp_path)
    student_key, other_key, staged_key, exhausted_key = (uuid4() for _ in range(4))
    for key in (student_key, other_key, staged_key, exhausted_key):
        storage.store(key, b"%PDF-1.7 synthetic")

    async with sessions.begin() as db:
        student_doc, _ = await _insert_cv(db, STUDENT.id, storage_key=student_key)
        other_doc, _ = await _insert_cv(db, OTHER_STUDENT.id, storage_key=other_key)
        await db.execute(
            text("""
                INSERT INTO cv_file_intents(storage_key,owner_id,purpose,due_at,failed_attempts)
                VALUES (:staged,:uid,'staged_upload',now(),0),
                       (:exhausted,:uid,'retired_document',now(),4)
            """),
            {"staged": staged_key, "exhausted": exhausted_key, "uid": STUDENT.id},
        )
        # Settled credit history + detached account + settled CV adaptation/claim.
        raw = (await (await db.connection()).get_raw_connection()).driver_connection
        account = await user_account(raw, STUDENT.id)
        award = Transfer("planner-opaque-award", "verified_post", "treasury", account, 5)
        charge = Transfer("planner-opaque-charge", "cv_charge", account, "treasury", 5)
        assert await post_transfer(raw, award)
        assert await post_transfer(raw, charge)
        run_id = uuid4()
        await db.execute(
            text("""
                INSERT INTO credit_cv_runs(id,user_id,request_key,state,cost)
                VALUES (:run,:uid,'settled-req','succeeded',0)
            """),
            {"run": run_id, "uid": STUDENT.id},
        )
        await db.execute(
            text("""
                INSERT INTO cv_adaptor_claims
                    (run_id,student_id,cv_document_id,opportunity_id,consent_version,requirements_digest)
                VALUES (:run,:uid,:doc,:opp,:consent,:digest)
            """),
            {
                "run": run_id,
                "uid": STUDENT.id,
                "doc": student_doc,
                "opp": OPPORTUNITY,
                "consent": CONSENT_HEX,
                "digest": DIGEST_HEX,
            },
        )
        await db.execute(
            text("""
                INSERT INTO cv_adaptations
                    (id,student_id,cv_document_id,opportunity_id,credit_run_id,
                     consent_version,source_digest,requirements_digest,assessments)
                VALUES (:id,:uid,:doc,:opp,:run,:consent,:digest,:digest,CAST(:assessments AS jsonb))
            """),
            {
                "id": uuid4(),
                "uid": STUDENT.id,
                "doc": student_doc,
                "opp": OPPORTUNITY,
                "run": run_id,
                "consent": CONSENT_HEX,
                "digest": DIGEST_HEX,
                "assessments": '[{"ok":true}]',
            },
        )
        # Unrelated user has active credit balance and must remain untouched.
        other_account = await user_account(raw, OTHER_STUDENT.id)
        assert await post_transfer(
            raw, Transfer("other-opaque-award", "verified_post", "treasury", other_account, 10)
        )
        # Pending non-dispatched outbox event for departing user is scrubbed.
        await enqueue_verification(db, STUDENT.id)
        await enqueue_notification(
            db,
            "data_export.finished",
            json.dumps(
                {"recipient_id": str(STUDENT.id), "job_id": str(uuid4()), "outcome": "ready"}
            ),
        )
        entries_before = (
            await db.execute(
                text(
                    "SELECT event_key,account_key,amount FROM credit_entries "
                    "WHERE event_key LIKE 'planner-%' ORDER BY event_key,account_key"
                )
            )
        ).all()

    pair = await _login(sessions, EMAIL)
    assert (
        await _delete_with_planner(sessions, STUDENT, pair.access_token) == "deletion_in_progress"
    )

    async with sessions() as db:
        # Departing user's personal records are gone.
        for table, col in [
            ("users", "id"),
            ("student_profiles", "user_id"),
            ("cv_documents", "user_id"),
            ("cv_adaptor_claims", "student_id"),
            ("cv_adaptations", "student_id"),
            ("applications", "student_id"),
            ("interest_requests", "student_id"),
            ("post_votes", "voter_id"),
            ("memberships", "user_id"),
            ("hidden_opportunities", "student_id"),
            ("notification_preferences", "user_id"),
            ("notification_receipts", "recipient_id"),
            ("notifications", "recipient_id"),
            ("data_export_jobs", "user_id"),
            ("credit_cv_runs", "user_id"),
        ]:
            assert (
                await db.scalar(
                    text(f"SELECT count(*) FROM {table} WHERE {col}=:uid"), {"uid": STUDENT.id}
                )
                == 0
            ), f"{table} still has rows for deleted user"

        # Retained anonymous/historical records stay intact.
        post = (
            await db.execute(text("SELECT author_id, body FROM posts WHERE id=:id"), {"id": POST})
        ).one()
        assert post.author_id is None and post.body == "Retained Body"
        assert (
            await db.scalar(
                text("SELECT reporter_id FROM reports WHERE id=:id"), {"id": REPORT_BY_STUDENT}
            )
            is None
        )
        assert (
            await db.scalar(
                text("SELECT target_user_id FROM reports WHERE id=:id"), {"id": REPORT_OF_STUDENT}
            )
            is None
        )
        assert await db.scalar(text("SELECT count(*) FROM reports")) == 2
        other_event = (
            await db.execute(
                text(
                    "SELECT actor_id, new_status FROM application_events WHERE application_id=:app"
                ),
                {"app": OTHER_APP},
            )
        ).one()
        assert other_event.actor_id is None and other_event.new_status == "under_review"
        assert (
            await db.scalar(
                text("SELECT count(*) FROM application_events WHERE application_id=:app"),
                {"app": STUDENT_APP},
            )
            == 0
        )

        # Immutable credit history preserved and account detached.
        assert (
            await db.execute(
                text(
                    "SELECT event_key,account_key,amount FROM credit_entries "
                    "WHERE event_key LIKE 'planner-%' ORDER BY event_key,account_key"
                )
            )
        ).all() == entries_before
        assert (
            await db.scalar(
                text("SELECT user_id IS NULL AND balance=0 FROM credit_accounts WHERE key=:k"),
                {"k": account},
            )
            is True
        )

        # Unrelated user's data is completely isolated and intact.
        assert (
            await db.scalar(
                text("SELECT count(*) FROM student_profiles WHERE user_id=:u"),
                {"u": OTHER_STUDENT.id},
            )
            == 1
        )
        assert (
            await db.scalar(
                text("SELECT id FROM cv_documents WHERE user_id=:u"), {"u": OTHER_STUDENT.id}
            )
            == other_doc
        )
        assert (
            await db.scalar(text("SELECT count(*) FROM applications WHERE id=:a"), {"a": OTHER_APP})
            == 1
        )
        assert (
            await db.scalar(
                text("SELECT count(*) FROM interest_requests WHERE student_id=:u"),
                {"u": OTHER_STUDENT.id},
            )
            == 1
        )
        assert (
            await db.scalar(
                text("SELECT count(*) FROM post_votes WHERE voter_id=:u"), {"u": OTHER_STUDENT.id}
            )
            == 1
        )
        assert (
            await db.scalar(
                text("SELECT count(*) FROM memberships WHERE user_id=:u"), {"u": OTHER_STUDENT.id}
            )
            == 1
        )
        assert (
            await db.scalar(
                text("SELECT count(*) FROM hidden_opportunities WHERE student_id=:u"),
                {"u": OTHER_STUDENT.id},
            )
            == 1
        )
        assert (
            await db.scalar(
                text("SELECT count(*) FROM notifications WHERE recipient_id=:u"),
                {"u": OTHER_STUDENT.id},
            )
            == 1
        )
        assert (
            await db.scalar(
                text("SELECT count(*) FROM data_export_jobs WHERE user_id=:u"),
                {"u": OTHER_STUDENT.id},
            )
            == 1
        )
        assert (
            await db.scalar(
                text("SELECT balance FROM credit_accounts WHERE user_id=:u"),
                {"u": OTHER_STUDENT.id},
            )
            == 10
        )

        # No non-CV file erasure jobs were created for CVs or DB bytea exports.
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_files")) == 0
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_log")) == 1

        # CV obligations: retired active key + staged + exhausted = 3 outstanding, 1 exhausted.
        cv = await read_cv_erasure_obligations(db, STUDENT.id)
        assert (
            cv.account_present,
            cv.current_documents,
            cv.outstanding_files,
            cv.exhausted_files,
            cv.unresolved_dispatches,
        ) == (False, 0, 3, 1, 0)

    # Existing CvCleanupWorker deletes eligible CV files and leaves exhausted intact.
    worker = CvCleanupWorker(
        transactions=create_cv_transactions(sessions),
        storage=storage,
        retry_delay=timedelta(minutes=5),
    )
    assert [await worker.run_once() for _ in range(3)] == ["deleted", "deleted", "idle"]
    for deleted_key in (student_key, staged_key):
        with pytest.raises(FileNotFoundError):
            storage.read(deleted_key)
    assert storage.read(other_key)
    assert storage.read(exhausted_key)


async def test_planner_blocks_unsupported_and_unresolved_non_cv_obligations(planner_sessions):
    sessions = planner_sessions
    pair = await _login(sessions, EMAIL)

    async def unsupported_storage(db, uid):
        return await prepare_account_erasure(
            db,
            uid,
            non_cv_collector=lambda _db, _u: _const(
                (PrivateStorageObligation(uuid4(), "s3_bucket"),)
            ),
        )

    async def unresolved_storage(db, uid):
        return await prepare_account_erasure(
            db,
            uid,
            non_cv_collector=lambda _db, _u: _const(
                (PrivateStorageObligation(uuid4(), "cv_local", resolved=False),)
            ),
        )

    async def _const(val):
        return val

    for bad_prepare in (unsupported_storage, unresolved_storage):
        with pytest.raises(ApiError) as exc:
            await _delete_with_planner(sessions, STUDENT, pair.access_token, prepare=bad_prepare)
        assert exc.value.status == 409
        assert exc.value.code == "deletion_blocked"

    async with sessions() as db:
        assert (
            await db.scalar(text("SELECT count(*) FROM users WHERE id=:u"), {"u": STUDENT.id}) == 1
        )
        assert (
            await db.scalar(
                text("SELECT count(*) FROM student_profiles WHERE user_id=:u"), {"u": STUDENT.id}
            )
            == 1
        )
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_log")) == 0


async def test_planner_blocks_duplicate_cv_intent_and_rolls_back(planner_sessions):
    sessions = planner_sessions
    async with sessions.begin() as db:
        _, key = await _insert_cv(db, STUDENT.id)
        await db.execute(
            text("""
                INSERT INTO cv_file_intents(storage_key,owner_id,purpose,due_at,failed_attempts)
                VALUES (:key,:uid,'staged_upload',now(),0)
            """),
            {"key": key, "uid": STUDENT.id},
        )
    pair = await _login(sessions, EMAIL)
    with pytest.raises(ApiError) as exc:
        await _delete_with_planner(sessions, STUDENT, pair.access_token)
    assert exc.value.status == 409
    assert exc.value.code == "deletion_blocked"

    async with sessions() as db:
        assert (
            await db.scalar(
                text("SELECT count(*) FROM cv_documents WHERE user_id=:u"), {"u": STUDENT.id}
            )
            == 1
        )
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_log")) == 0


async def test_planner_blocks_owner_with_opportunities(planner_sessions):
    sessions = planner_sessions
    async with sessions.begin() as db:
        await db.execute(
            text("UPDATE users SET role='owner' WHERE id=:u"),
            {"u": STUDENT.id},
        )
        await db.execute(
            text("""
                INSERT INTO opportunities(id,owner_id,institution_id,title,description,deadline)
                VALUES (:id,:u,:inst,'Owned Opp','Desc',now()+interval '1 day')
            """),
            {"id": uuid4(), "u": STUDENT.id, "inst": INSTITUTION},
        )
    owner_actor = replace(STUDENT, role="owner")
    pair = await _login(sessions, EMAIL)
    with pytest.raises(ApiError) as exc:
        await _delete_with_planner(sessions, owner_actor, pair.access_token)
    assert exc.value.status == 409
    assert exc.value.code == "owner_has_opportunities"

    async with sessions() as db:
        assert (
            await db.scalar(text("SELECT count(*) FROM users WHERE id=:u"), {"u": STUDENT.id}) == 1
        )


@pytest.mark.parametrize(
    "credit_blocker",
    ["balance", "reserved_run", "identifying_event", "reserved_usage", "undelivered_credit_notice"],
)
async def test_planner_reuses_credit_blockers_and_rolls_back(planner_sessions, credit_blocker):
    sessions = planner_sessions
    async with sessions.begin() as db:
        await db.execute(text("SELECT 1"))
        raw = (await (await db.connection()).get_raw_connection()).driver_connection
        account = await user_account(raw, STUDENT.id)
        if credit_blocker == "balance":
            assert await post_transfer(
                raw, Transfer("nonzero-bal", "verified_post", "treasury", account, 3)
            )
        elif credit_blocker == "reserved_run":
            await db.execute(
                text("""
                    INSERT INTO credit_cv_runs(id,user_id,request_key,state,cost)
                    VALUES (:id,:u,'active-run','reserved',0)
                """),
                {"id": uuid4(), "u": STUDENT.id},
            )
        elif credit_blocker == "identifying_event":
            assert await post_transfer(
                raw,
                Transfer(f"reward:{STUDENT.id}", "verified_post", "treasury", account, 1),
            )
            assert await post_transfer(
                raw,
                Transfer("spend-back", "cv_charge", account, "treasury", 1),
            )
        elif credit_blocker == "reserved_usage":
            await db.execute(
                text("""
                    INSERT INTO ai_monthly_usage(user_id,month_start,used_count,reserved_count)
                    VALUES (:u,date_trunc('month',now())::date,0,1)
                """),
                {"u": STUDENT.id},
            )
        elif credit_blocker == "undelivered_credit_notice":
            await db.execute(
                text("""
                    INSERT INTO credit_notification_outbox
                        (event_key,recipient_id,question_id,amount,boost_payout_amount)
                    VALUES ('credit-notice-1',:u,:q,1,0)
                """),
                {"u": STUDENT.id, "q": POST},
            )

    pair = await _login(sessions, EMAIL)
    with pytest.raises(ApiError) as exc:
        await _delete_with_planner(sessions, STUDENT, pair.access_token)
    assert exc.value.status == 409
    assert exc.value.code == "deletion_blocked"

    async with sessions() as db:
        assert (
            await db.scalar(text("SELECT count(*) FROM users WHERE id=:u"), {"u": STUDENT.id}) == 1
        )
        assert (
            await db.scalar(
                text("SELECT count(*) FROM student_profiles WHERE user_id=:u"), {"u": STUDENT.id}
            )
            == 1
        )
        assert await db.scalar(text("SELECT count(*) FROM account_erasure_log")) == 0


async def test_planner_fences_in_flight_ai_summary_and_concurrent_profile_writer(planner_sessions):
    sessions = planner_sessions
    async with sessions.begin() as db:
        doc_id, key = await _insert_cv(db, STUDENT.id)
        token = uuid4()
        dispatch_id = uuid4()
        await db.execute(
            text("""
                UPDATE cv_summaries
                SET attempt_count=1, claim_token=:tok, lease_until=clock_timestamp()+interval '5 minutes'
                WHERE cv_document_id=:doc
            """),
            {"tok": token, "doc": doc_id},
        )
        await db.execute(
            text("""
                INSERT INTO cv_summary_dispatch_intents(dispatch_id,owner_id,cv_document_id,claim_token)
                VALUES (:d,:u,:doc,:tok)
            """),
            {"d": dispatch_id, "u": STUDENT.id, "doc": doc_id, "tok": token},
        )

    claim = SummaryClaim(
        document_id=doc_id,
        user_id=STUDENT.id,
        storage_key=key,
        consent_version=CONSENT_HEX,
        token=token,
        attempt_count=1,
        lease_until=datetime.now(UTC) + timedelta(minutes=5),
    )

    pair = await _login(sessions, EMAIL)
    entered, release = asyncio.Event(), asyncio.Event()

    async def holding_prepare(db, uid):
        result = await prepare_account_erasure(db, uid)
        entered.set()
        await release.wait()
        return result

    async def concurrent_profile_write():
        async with sessions.begin() as db:
            repo = SqlProfileRepository(db)
            if not await repo.lock_student(STUDENT.id):
                return "denied"
            await repo.save(STUDENT.id, ProfileData(skills=["Stale"]))
            return "saved"

    async def concurrent_refresh():
        async with sessions() as db:
            return await AuthService(SqlAuthRepository(db), CONFIG).refresh(pair.refresh_token)

    deletion = asyncio.create_task(
        _delete_with_planner(sessions, STUDENT, pair.access_token, prepare=holding_prepare)
    )
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        writer_task = asyncio.create_task(concurrent_profile_write())
        refresh_task = asyncio.create_task(concurrent_refresh())
        login_task = asyncio.create_task(_login(sessions, EMAIL))
    finally:
        release.set()

    assert await asyncio.wait_for(deletion, timeout=5) == "deletion_in_progress"
    writer_result, refresh_result, login_result = await asyncio.wait_for(
        asyncio.gather(writer_task, refresh_task, login_task, return_exceptions=True),
        timeout=5,
    )
    assert writer_result == "denied"
    assert isinstance(refresh_result, ApiError) and refresh_result.status == 401
    assert isinstance(login_result, ApiError) and login_result.status == 401

    # Late AI summary completion is fenced and cannot recreate summary data.
    async with sessions.begin() as db:
        repo = SqlCvSummaryRepository(db)
        assert not await repo.finish(
            claim,
            CvSummaryResult(status="ready", summary={"skills": ["Leaked"], "interests": []}),
            retry_delay=timedelta(minutes=5),
        )
        assert await db.scalar(text("SELECT count(*) FROM cv_summaries")) == 0
        cv = await read_cv_erasure_obligations(db, STUDENT.id)
        assert cv.unresolved_dispatches == 1
        assert not cv.tracked_obligations_clear


async def test_planner_requires_active_transaction(planner_sessions):
    sessions = planner_sessions
    async with sessions() as db:
        with pytest.raises(RuntimeError, match="active transaction"):
            await prepare_account_erasure(db, STUDENT.id)


async def test_planner_blocks_and_fences_in_flight_cv_adaptor_claim_and_run(planner_sessions):
    sessions = planner_sessions
    run_id = uuid4()
    async with sessions.begin() as db:
        doc_id, _ = await _insert_cv(db, STUDENT.id)
        await db.execute(
            text("""
                INSERT INTO credit_cv_runs(id,user_id,request_key,state,cost)
                VALUES (:run,:uid,'inflight-adaptor','reserved',0)
            """),
            {"run": run_id, "uid": STUDENT.id},
        )
        await db.execute(
            text("""
                INSERT INTO cv_adaptor_claims
                    (run_id,student_id,cv_document_id,opportunity_id,consent_version,requirements_digest)
                VALUES (:run,:uid,:doc,:opp,:consent,:digest)
            """),
            {
                "run": run_id,
                "uid": STUDENT.id,
                "doc": doc_id,
                "opp": OPPORTUNITY,
                "consent": CONSENT_HEX,
                "digest": DIGEST_HEX,
            },
        )

    pair = await _login(sessions, EMAIL)
    with pytest.raises(ApiError) as exc:
        await _delete_with_planner(sessions, STUDENT, pair.access_token)
    assert exc.value.status == 409
    assert exc.value.code == "deletion_blocked"

    # Once the adaptor run settles, deletion proceeds and serializes with a
    # concurrent adaptor writer trying to insert an adaptation for the user.
    async with sessions.begin() as db:
        await db.execute(
            text("UPDATE credit_cv_runs SET state='succeeded' WHERE id=:run"),
            {"run": run_id},
        )

    entered, release = asyncio.Event(), asyncio.Event()

    async def holding_prepare(db, uid):
        result = await prepare_account_erasure(db, uid)
        entered.set()
        await release.wait()
        return result

    async def late_adaptor_insert():
        async with sessions.begin() as db:
            return await db.scalar(
                text("""
                    INSERT INTO cv_adaptations
                        (id,student_id,cv_document_id,opportunity_id,credit_run_id,
                         consent_version,source_digest,requirements_digest,assessments)
                    SELECT :id,u.id,d.id,o.id,r.id,d.consent_version,
                           :digest,:digest,CAST(:assessments AS jsonb)
                    FROM users AS u
                    JOIN cv_documents AS d ON d.user_id=u.id
                    JOIN credit_cv_runs AS r ON r.user_id=u.id
                    JOIN opportunities AS o ON o.id=:opp
                    WHERE u.id=:uid AND r.id=:run AND r.state='reserved'
                    FOR UPDATE OF u,d,r,o
                    RETURNING id
                """),
                {
                    "id": uuid4(),
                    "uid": STUDENT.id,
                    "opp": OPPORTUNITY,
                    "run": run_id,
                    "digest": DIGEST_HEX,
                    "assessments": '[{"ok":true}]',
                },
            )

    deletion = asyncio.create_task(
        _delete_with_planner(sessions, STUDENT, pair.access_token, prepare=holding_prepare)
    )
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        adaptor_task = asyncio.create_task(late_adaptor_insert())
    finally:
        release.set()

    assert await asyncio.wait_for(deletion, timeout=5) == "deletion_in_progress"
    assert await asyncio.wait_for(adaptor_task, timeout=5) is None
    async with sessions() as db:
        assert (
            await db.scalar(
                text("SELECT count(*) FROM cv_adaptor_claims WHERE student_id=:u"),
                {"u": STUDENT.id},
            )
            == 0
        )
        assert (
            await db.scalar(
                text("SELECT count(*) FROM cv_adaptations WHERE student_id=:u"),
                {"u": STUDENT.id},
            )
            == 0
        )
