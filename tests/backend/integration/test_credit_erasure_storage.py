"""Account-deletion credit policy on the current migrated credit schema."""

import asyncio
from uuid import uuid4

import asyncpg
import pytest
from postgres import requires_postgres
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_account_erasure_storage import (
    CONFIG,
    OPPORTUNITY,
    OWNER,
    PASSWORD,
    STUDENT,
    delete_test_account,
    login,
)
from test_account_erasure_storage import erasure_sessions as erasure_sessions

from app.auth.deletion import AccountDeletion, SqlAccountDeletion
from app.credits import ledger
from app.credits.erasure import prepare_credit_erasure
from app.credits.service import CreditSettings, PostgresCredits
from app.errors import ApiError

UID = STUDENT.id
pytestmark = requires_postgres


@pytest.fixture
def credits(erasure_sessions):
    return erasure_sessions


async def driver(db):
    await db.execute(text("SELECT 1"))
    bind = await db.connection()
    return (await bind.get_raw_connection()).driver_connection


async def read(sessions, statement, **params):
    async with sessions() as db:
        return await db.scalar(text(statement), params)


async def prepare(db, user_id):
    await prepare_credit_erasure(db, user_id)
    return ()


async def erase(sessions):
    pair = await login(sessions, STUDENT)
    return await delete_test_account(sessions, STUDENT, pair.access_token, prepare)


async def seed_settled(db):
    connection = await driver(db)
    account = await ledger.user_account(connection, UID)
    escrow = await ledger.escrow_account(connection, f"question:{uuid4()}")
    await ledger.post_transfer(
        connection, ledger.Transfer("award", "verified_post", "treasury", account, 12)
    )
    await ledger.post_transfer(
        connection, ledger.Transfer("spent", "cv_charge", account, "treasury", 12)
    )
    await connection.execute(
        "INSERT INTO credit_question_boosts VALUES ($1,$2,$3,true,NULL)",
        uuid4(),
        UID,
        escrow,
    )
    await connection.execute(
        """INSERT INTO credit_cv_runs(id,user_id,request_key,cost,state)
           VALUES ($1,$2,'private request',0,'succeeded')""",
        uuid4(),
        UID,
    )
    await connection.execute(
        """INSERT INTO credit_notification_outbox
           (event_key,recipient_id,question_id,amount,boost_payout_amount,delivered_at)
           VALUES ('delivered',$1,$2,5,5,now())""",
        UID,
        uuid4(),
    )
    await connection.fetchval(
        "SELECT reserve_ai_allowance($1,DATE '2026-12-01','chatbot','private',10,$2)",
        UID,
        uuid4(),
    )
    await connection.execute(
        "SELECT finish_ai_allowance(id,true) FROM ai_allowance_reservations WHERE user_id=$1",
        UID,
    )
    return account, escrow


async def test_settled_erasure_keeps_the_balanced_ledger_without_user_mapping(credits):
    async with credits.begin() as db:
        account, escrow = await seed_settled(db)
    async with credits() as db:
        before = (
            await db.execute(text("SELECT * FROM credit_entries ORDER BY event_key,account_key"))
        ).all()

    assert await erase(credits) == "deleted"
    async with credits() as db:
        assert (
            await db.execute(text("SELECT * FROM credit_entries ORDER BY event_key,account_key"))
        ).all() == before
        saved = (
            await db.execute(
                text("SELECT user_id,balance FROM credit_accounts WHERE key=:key"), {"key": account}
            )
        ).one()
        assert saved.user_id is None and saved.balance == 0
    assert (
        await read(credits, "SELECT balance FROM credit_accounts WHERE key=:key", key=escrow) == 0
    )
    assert await read(credits, "SELECT count(*) FROM credit_transactions") == 2
    assert (
        await read(
            credits,
            """SELECT count(*) FROM (SELECT event_key FROM credit_entries GROUP BY event_key
           HAVING count(*)<>2 OR sum(amount)<>0) AS unbalanced""",
        )
        == 0
    )
    for table in (
        "credit_question_boosts",
        "credit_cv_runs",
        "credit_notification_outbox",
        "ai_monthly_usage",
        "ai_allowance_reservations",
    ):
        assert await read(credits, f"SELECT count(*) FROM {table}") == 0


@pytest.mark.parametrize(
    "blocker",
    [
        "balance",
        "quota",
        "cv",
        "boost",
        "escrow",
        "payout",
        "profile_key",
        "voter_key",
        "account_key",
    ],
)
async def test_credit_blockers_leave_the_user_and_ledger_intact(credits, blocker):
    async with credits.begin() as db:
        connection = await driver(db)
        account = await ledger.user_account(connection, UID)
        if blocker == "balance":
            await ledger.post_transfer(
                connection, ledger.Transfer("award", "verified_post", "treasury", account, 5)
            )
        elif blocker == "quota":
            await connection.fetchval(
                "SELECT reserve_ai_allowance($1,DATE '2026-12-01','chatbot','pending',10,$2)",
                UID,
                uuid4(),
            )
        elif blocker == "cv":
            await connection.execute(
                "INSERT INTO credit_cv_runs(id,user_id,request_key,cost) VALUES ($1,$2,'cv',0)",
                uuid4(),
                UID,
            )
        elif blocker in {"boost", "escrow"}:
            question = uuid4()
            escrow = await ledger.escrow_account(connection, f"question:{question}")
            await connection.execute(
                "INSERT INTO credit_question_boosts VALUES ($1,$2,$3,$4,NULL)",
                question,
                UID,
                escrow,
                blocker == "escrow",
            )
            if blocker == "escrow":
                await ledger.post_transfer(
                    connection, ledger.Transfer("held", "boost", "treasury", escrow, 5)
                )
        elif blocker == "payout":
            await connection.execute(
                """INSERT INTO credit_notification_outbox
                   (event_key,recipient_id,question_id,amount,boost_payout_amount)
                   VALUES ('pending',$1,$2,5,5)""",
                UID,
                uuid4(),
            )
        elif blocker in {"profile_key", "voter_key"}:
            key = f"profile:{UID}" if blocker == "profile_key" else f"upvote:{uuid4()}:{UID}"
            target = account
            if blocker == "voter_key":
                other = await connection.fetchval("SELECT id FROM users WHERE id<>$1", UID)
                target = await ledger.user_account(connection, other)
            await ledger.post_transfer(
                connection, ledger.Transfer(key, "reward", "treasury", target, 5)
            )
            if blocker == "profile_key":
                await ledger.post_transfer(
                    connection, ledger.Transfer("spent", "cv_charge", target, "treasury", 5)
                )
        elif blocker == "account_key":
            await connection.execute(
                "UPDATE credit_accounts SET key=$1 WHERE user_id=$2", f"user:{UID}", UID
            )

    with pytest.raises(ApiError) as blocked:
        await erase(credits)
    assert (blocked.value.status, blocked.value.code) == (409, "deletion_blocked")
    assert (
        await read(credits, "SELECT user_id FROM credit_accounts WHERE user_id=:id", id=UID) == UID
    )
    assert await read(credits, "SELECT count(*) FROM account_erasure_log") == 0


@pytest.mark.parametrize(
    "kind,amount", [("profile", 0), ("profile", 10), ("upvote", 0), ("upvote", 2)]
)
async def test_real_reward_methods_block_identifying_history_even_without_a_balance(
    credits, kind, amount
):
    service = PostgresCredits(None, None)
    answer = uuid4()
    async with credits.begin() as db:
        connection = await driver(db)
        if kind == "profile":
            assert (
                await service.reward_profile(
                    connection, policy=CreditSettings(profile_completion_reward=amount), user_id=UID
                )
                == amount
            )
            if amount:
                account = await ledger.user_account(connection, UID)
                await ledger.post_transfer(
                    connection, ledger.Transfer("spent", "cv_charge", account, "treasury", amount)
                )
        else:
            assert (
                await service.reward_upvote(
                    connection,
                    policy=CreditSettings(answer_upvote_reward=amount),
                    answer_id=answer,
                    voter_id=UID,
                    author_id=OWNER,
                )
                == amount
            )
    with pytest.raises(ApiError) as blocked:
        await erase(credits)
    assert blocked.value.code == "deletion_blocked"
    assert await read(credits, "SELECT count(*) FROM users WHERE id=:uid", uid=UID) == 1
    assert await read(credits, "SELECT count(*) FROM credit_reward_events") == 1


@pytest.mark.parametrize("kind", ["profile", "upvote"])
async def test_reward_writer_cannot_pass_deletion_after_the_source_is_locked(credits, kind):
    service = PostgresCredits(None, None)
    pair = await login(credits, STUDENT)
    prepared, release = asyncio.Event(), asyncio.Event()

    async def pause(db, user_id):
        await prepare_credit_erasure(db, user_id)
        prepared.set()
        await release.wait()
        return ()

    async def award(db):
        connection = await driver(db)
        if kind == "profile":
            return await service.reward_profile(
                connection, policy=CreditSettings(profile_completion_reward=0), user_id=UID
            )
        return await service.reward_upvote(
            connection,
            policy=CreditSettings(answer_upvote_reward=0),
            answer_id=uuid4(),
            voter_id=UID,
            author_id=OWNER,
        )

    deletion = asyncio.create_task(delete_test_account(credits, STUDENT, pair.access_token, pause))
    try:
        await asyncio.wait_for(prepared.wait(), timeout=5)
        with pytest.raises(asyncpg.LockNotAvailableError):
            async with credits.begin() as db:
                await db.execute(text("SET LOCAL lock_timeout='300ms'"))
                await award(db)
    finally:
        release.set()
    assert await asyncio.wait_for(deletion, timeout=5) == "deleted"
    with pytest.raises(ledger.CreditError, match="no longer active"):
        async with credits.begin() as db:
            await award(db)
    assert await read(credits, "SELECT count(*) FROM credit_reward_events") == 0


async def test_adaptation_claim_blocks_then_settled_result_cascades_with_durable_cv_cleanup(
    credits,
):
    document, storage_key, run, adaptation = (uuid4() for _ in range(4))
    digest = "a" * 64
    async with credits.begin() as db:
        await db.execute(
            text("""
                INSERT INTO cv_documents
                    (id,user_id,storage_key,size_bytes,consent_version,consented_at,uploaded_at)
                VALUES (:document,:uid,:storage,1000,:digest,now(),now())
            """),
            {"document": document, "uid": UID, "storage": storage_key, "digest": digest},
        )
        await db.execute(
            text(
                "INSERT INTO credit_cv_runs(id,user_id,request_key,cost) VALUES (:run,:uid,'adapt',0)"
            ),
            {"run": run, "uid": UID},
        )
        await db.execute(
            text("""
                INSERT INTO cv_adaptor_claims
                    (run_id,student_id,cv_document_id,opportunity_id,consent_version,requirements_digest)
                VALUES (:run,:uid,:document,:opportunity,:digest,:digest)
            """),
            {
                "run": run,
                "uid": UID,
                "document": document,
                "opportunity": OPPORTUNITY,
                "digest": digest,
            },
        )

    with pytest.raises(ApiError) as blocked:
        await erase(credits)
    assert blocked.value.code == "deletion_blocked"
    assert await read(credits, "SELECT count(*) FROM cv_adaptor_claims") == 1
    assert await read(credits, "SELECT count(*) FROM account_erasure_log") == 0

    async with credits.begin() as db:
        await db.execute(text("DELETE FROM cv_adaptor_claims WHERE run_id=:run"), {"run": run})
        await db.execute(
            text("UPDATE credit_cv_runs SET state='succeeded' WHERE id=:run"), {"run": run}
        )
        await db.execute(
            text("""
                INSERT INTO cv_adaptations
                    (id,student_id,cv_document_id,opportunity_id,credit_run_id,
                     consent_version,source_digest,requirements_digest,assessments)
                VALUES (:adaptation,:uid,:document,:opportunity,:run,
                        :digest,:digest,:digest,'[{}]'::jsonb)
            """),
            {
                "adaptation": adaptation,
                "uid": UID,
                "document": document,
                "opportunity": OPPORTUNITY,
                "run": run,
                "digest": digest,
            },
        )
        await db.execute(
            text(
                "INSERT INTO cv_suggestions(adaptation_id,ordinal,payload) VALUES (:id,0,'{}'::jsonb)"
            ),
            {"id": adaptation},
        )

    assert await erase(credits) == "deletion_in_progress"
    for table in (
        "cv_documents",
        "credit_cv_runs",
        "cv_adaptations",
        "cv_suggestions",
        "cv_adaptor_claims",
    ):
        assert await read(credits, f"SELECT count(*) FROM {table}") == 0
    assert (
        await read(
            credits,
            "SELECT count(*) FROM cv_file_intents WHERE storage_key=:key",
            key=storage_key,
        )
        == 1
    )
    with pytest.raises(DBAPIError):
        async with credits.begin() as db:
            await db.execute(
                text("""
                    INSERT INTO cv_adaptations
                        (id,student_id,cv_document_id,opportunity_id,credit_run_id,
                         consent_version,source_digest,requirements_digest,assessments)
                    VALUES (:adaptation,:uid,:document,:opportunity,:run,
                            :digest,:digest,:digest,'[{}]'::jsonb)
                """),
                {
                    "adaptation": uuid4(),
                    "uid": UID,
                    "document": document,
                    "opportunity": OPPORTUNITY,
                    "run": run,
                    "digest": digest,
                },
            )


async def test_confirmation_failure_rolls_back_credit_detachment_and_cleanup(credits):
    async with credits.begin() as db:
        account, _ = await seed_settled(db)
    pair = await login(credits, STUDENT)

    async def deny(db, user_id):
        assert await db.scalar(
            text("SELECT user_id IS NULL FROM credit_accounts WHERE key=:key"), {"key": account}
        )
        raise ApiError(409, "deletion_blocked", "Confirmation unavailable.")

    async def unexpected_file(*_):
        pytest.fail("No file job may be committed")

    async with credits() as db:
        service = AccountDeletion(SqlAccountDeletion(db, prepare, deny, unexpected_file), CONFIG)
        with pytest.raises(ApiError, match="Confirmation unavailable"):
            await service.delete(STUDENT, pair.access_token, PASSWORD, confirmed=True)
    assert (
        await read(credits, "SELECT user_id FROM credit_accounts WHERE key=:key", key=account)
        == UID
    )
    assert await read(credits, "SELECT recipient_id FROM credit_notification_outbox") == UID
    assert await read(credits, "SELECT user_id FROM credit_cv_runs") == UID
    assert await read(credits, "SELECT asker_id FROM credit_question_boosts") == UID
    assert await read(credits, "SELECT count(*) FROM credit_entries") == 4
    assert await read(credits, "SELECT count(*) FROM account_erasure_log") == 0


async def test_inflight_ledger_credit_cannot_be_erased(credits):
    async with credits.begin() as db:
        account = await ledger.user_account(await driver(db), UID)
    pair = await login(credits, STUDENT)
    async with credits.begin() as posting:
        await ledger.post_transfer(
            await driver(posting), ledger.Transfer("overlap", "award", "treasury", account, 5)
        )
        with pytest.raises(ApiError) as contended:
            await asyncio.wait_for(
                delete_test_account(credits, STUDENT, pair.access_token, prepare), timeout=5
            )
        assert (contended.value.status, contended.value.code) == (503, "deletion_unavailable")
        assert contended.value.__context__ is None

    with pytest.raises(ApiError) as unsettled:
        await delete_test_account(credits, STUDENT, pair.access_token, prepare)
    assert unsettled.value.code == "deletion_blocked"
    assert (
        await read(credits, "SELECT balance FROM credit_accounts WHERE key=:key", key=account) == 5
    )
    assert await read(credits, "SELECT count(*) FROM credit_entries") == 2


async def test_concurrent_quota_writer_cannot_reserve_after_erasure(credits):
    pair = await login(credits, STUDENT)
    prepared, release = asyncio.Event(), asyncio.Event()

    async def pause(db, user_id):
        await prepare_credit_erasure(db, user_id)
        prepared.set()
        await release.wait()
        return ()

    statement = text(
        "SELECT reserve_ai_allowance(:uid,DATE '2026-12-01','chatbot','late',10,:reservation)"
    )
    params = {"uid": UID, "reservation": uuid4()}
    deletion = asyncio.create_task(delete_test_account(credits, STUDENT, pair.access_token, pause))
    try:
        await asyncio.wait_for(prepared.wait(), timeout=5)
        with pytest.raises(DBAPIError) as blocked:
            async with credits.begin() as db:
                await db.execute(text("SET LOCAL lock_timeout='300ms'"))
                await db.execute(statement, params)
        assert blocked.value.orig.sqlstate == "55P03"
    finally:
        release.set()
    assert await asyncio.wait_for(deletion, timeout=5) == "deleted"
    with pytest.raises(DBAPIError) as denied:
        async with credits.begin() as db:
            await db.execute(statement, params)
    assert denied.value.orig.sqlstate == "23503"
    assert await read(credits, "SELECT count(*) FROM ai_allowance_reservations") == 0


async def test_late_credit_post_cannot_use_detached_account(credits):
    async with credits.begin() as db:
        account = await ledger.user_account(await driver(db), UID)
    transfer = ledger.Transfer("late-award", "award", "treasury", account, 5)
    pair = await login(credits, STUDENT)
    prepared, release = asyncio.Event(), asyncio.Event()

    async def pause(db, user_id):
        await prepare_credit_erasure(db, user_id)
        prepared.set()
        await release.wait()
        return ()

    deletion = asyncio.create_task(delete_test_account(credits, STUDENT, pair.access_token, pause))
    try:
        await asyncio.wait_for(prepared.wait(), timeout=5)
        with pytest.raises(asyncpg.LockNotAvailableError) as blocked:
            async with credits.begin() as db:
                await db.execute(text("SET LOCAL lock_timeout='300ms'"))
                await ledger.post_transfer(await driver(db), transfer)
        assert blocked.value.sqlstate == "55P03"
    finally:
        release.set()
    assert await asyncio.wait_for(deletion, timeout=5) == "deleted"
    with pytest.raises(ledger.CreditError, match="no longer active"):
        async with credits.begin() as db:
            await ledger.post_transfer(await driver(db), transfer)
    assert await read(credits, "SELECT count(*) FROM credit_transactions") == 0
