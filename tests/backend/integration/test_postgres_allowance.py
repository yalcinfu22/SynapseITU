import asyncio
import os
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from ai_search_fakes import TODAY, FakeSummaries, FakeSwitch, student_world

from app.ai_search.ports import ReservationAlreadyClaimed
from app.ai_search.postgres import PostgresAISearch
from app.auth.current_user import CurrentUser, authenticate
from app.credits.allowance import AllowancePolicy
from app.credits.cv_runs import CVRunAlreadyStarted, CVRunCredits, PaidRunConfirmationRequired
from app.credits.ledger import CreditError, InsufficientCredits
from app.credits.postgres_allowance import PostgresAllowance
from app.credits.profile_reward import profile_reward_factory
from app.credits.service import Answer, CreditSettings, PostgresCredits
from app.eligibility.service import EligibilityService, InMemoryStore
from app.main import create_app

MIGRATIONS = Path(__file__).resolve().parents[3] / "backend" / "migrations"
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def allowance_context():
    dsn = os.getenv("SYNAPSEITU_ALLOWANCE_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set SYNAPSEITU_ALLOWANCE_TEST_DATABASE_URL to run PostgreSQL tests")
    import asyncpg

    schema = f"allowance_test_{uuid4().hex}"
    connection = await asyncpg.connect(dsn)
    try:
        await connection.execute(f'CREATE SCHEMA "{schema}"')
        await connection.execute(f'SET search_path TO "{schema}"')
        await connection.execute("CREATE TABLE users (id uuid PRIMARY KEY)")
        await connection.execute((MIGRATIONS / "credit_allowance.up.sql").read_text())
        await connection.execute((MIGRATIONS / "allowance_reservation_lease.up.sql").read_text())
        await connection.execute((MIGRATIONS / "credit_ledger.up.sql").read_text())
        student = uuid4()
        await connection.execute("INSERT INTO users (id) VALUES ($1)", student)
        async with asyncpg.create_pool(
            dsn, min_size=2, max_size=6, server_settings={"search_path": schema}
        ) as pool:
            yield pool, str(student)
        await connection.execute((MIGRATIONS / "credit_ledger.down.sql").read_text())
        await connection.execute((MIGRATIONS / "allowance_reservation_lease.down.sql").read_text())
        await connection.execute((MIGRATIONS / "credit_allowance.down.sql").read_text())
        await connection.execute((MIGRATIONS / "credit_allowance.up.sql").read_text())
        await connection.execute((MIGRATIONS / "allowance_reservation_lease.up.sql").read_text())
        await connection.execute((MIGRATIONS / "credit_ledger.up.sql").read_text())
        assert await connection.fetchval(
            "SELECT EXISTS (SELECT 1 FROM users WHERE id = $1)", student
        )
    finally:
        try:
            await connection.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        finally:
            await connection.close()


async def settings():
    return AllowancePolicy(monthly_limit=1)


async def balance(_):
    return 10


async def test_concurrent_reservations_and_retries(allowance_context):
    pool, student = allowance_context
    first = PostgresAllowance(pool, settings, balance)
    second = PostgresAllowance(pool, settings, balance)
    attempts = await asyncio.gather(
        *(
            store.reserve(student, "ai_search", f"request-{index}")
            for index, store in enumerate([first, second] * 6)
        )
    )
    [(index, reservation)] = [(i, hold) for i, hold in enumerate(attempts) if hold is not None]
    with pytest.raises(ReservationAlreadyClaimed):
        await second.reserve(student, "ai_search", f"request-{index}")
    assert await second.reserve(student, "cv_adaptor", "another") is None
    await asyncio.gather(first.release(reservation), second.release(reservation))
    retry = await second.reserve(student, "ai_search", f"request-{index}")
    assert retry is not None and retry != reservation
    await asyncio.gather(first.settle(retry), second.settle(retry))
    with pytest.raises(ReservationAlreadyClaimed):
        await second.reserve(student, "ai_search", f"request-{index}")
    await first.release(retry)
    assert (await second.options(student)).remaining_runs == 0
    counts = await pool.fetchrow("SELECT reserved_count, used_count FROM ai_monthly_usage")
    assert tuple(counts) == (0, 1)


async def test_rollover_keeps_existing_request_and_releases_original_month(allowance_context):
    pool, student = allowance_context
    old = PostgresAllowance(pool, settings, balance, lambda: date(2026, 11, 30))
    new = PostgresAllowance(pool, settings, balance, lambda: date(2026, 12, 1))
    held = await old.reserve(student, "ai_search", "old")
    assert held is not None
    with pytest.raises(ReservationAlreadyClaimed):
        await new.reserve(student, "ai_search", "old")
    current = await new.reserve(student, "ai_search", "new")
    assert current is not None and current != held
    await new.release(held)
    assert (await old.options(student)).remaining_runs == 1
    assert (await new.options(student)).remaining_runs == 0


async def test_matching_request_keys_have_one_postgres_owner(allowance_context):
    pool, student = allowance_context
    stores = [PostgresAllowance(pool, settings, balance) for _ in range(2)]
    claims = await asyncio.gather(
        *(store.reserve(student, "ai_search", "same-request") for store in stores),
        return_exceptions=True,
    )
    [owner] = [claim for claim in claims if isinstance(claim, str)]
    assert sum(isinstance(claim, ReservationAlreadyClaimed) for claim in claims) == 1
    await stores[claims.index(owner)].settle(owner)
    counts = await pool.fetchrow("SELECT reserved_count, used_count FROM ai_monthly_usage")
    assert tuple(counts) == (0, 1)


async def assert_balanced(pool):
    assert await pool.fetchval("SELECT sum(balance) = 0 FROM credit_accounts")
    assert not await pool.fetchval(
        "SELECT EXISTS (SELECT 1 FROM credit_accounts WHERE kind <> 'treasury' AND balance < 0)"
    )
    assert not await pool.fetchval(
        "SELECT EXISTS (SELECT 1 FROM credit_transactions AS t LEFT JOIN credit_entries AS e "
        "USING (event_key) GROUP BY t.event_key HAVING count(e.amount) <> 2 OR sum(e.amount) <> 0)"
    )


async def test_profile_reward_follows_the_callers_commit_or_rollback(allowance_context):
    pool, _ = allowance_context
    user_id = uuid4()
    policy = CreditSettings()
    credits = PostgresCredits(pool, SimpleNamespace())

    with pytest.raises(RuntimeError, match="abort account change"):
        async with pool.acquire() as connection, connection.transaction():
            await connection.execute("INSERT INTO users VALUES ($1)", user_id)
            assert await credits.reward_profile(connection, policy=policy, user_id=user_id) == 10
            raise RuntimeError("abort account change")

    assert not await pool.fetchval("SELECT EXISTS (SELECT 1 FROM users WHERE id = $1)", user_id)
    assert not await pool.fetchval(
        "SELECT EXISTS (SELECT 1 FROM credit_reward_events WHERE event_key = $1)",
        f"profile:{user_id}",
    )
    assert await credits.balance(str(user_id)) == 0

    async with pool.acquire() as connection, connection.transaction():
        await connection.execute("INSERT INTO users VALUES ($1)", user_id)
        assert await credits.reward_profile(connection, policy=policy, user_id=user_id) == 10

    assert await credits.balance(str(user_id)) == 10
    await assert_balanced(pool)


async def test_sqlalchemy_profile_reward_shares_profile_write_transaction(allowance_context):
    from sqlalchemy import make_url, text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    pool, student = allowance_context
    user_id = UUID(student)
    shared_reader = SimpleNamespace(credit_parameters=AsyncMock())
    credits = PostgresCredits(pool, shared_reader)
    await pool.execute("CREATE TABLE profile_updates (user_id uuid PRIMARY KEY)")
    await pool.execute("CREATE TABLE profile_reward_policy (amount integer NOT NULL)")
    await pool.execute("INSERT INTO profile_reward_policy VALUES (22)")

    def bind_policy(session):
        async def credit_parameters():
            amount = await session.scalar(text("SELECT amount FROM profile_reward_policy"))
            return CreditSettings(profile_completion_reward=amount)

        return SimpleNamespace(credit_parameters=credit_parameters)

    reward_factory = profile_reward_factory(credits, policy_reader_for_session=bind_policy)
    schema = await pool.fetchval("SELECT current_schema()")
    url = make_url(os.environ["SYNAPSEITU_ALLOWANCE_TEST_DATABASE_URL"])
    engine = create_async_engine(
        url.set(drivername="postgresql+asyncpg"),
        connect_args={"server_settings": {"search_path": schema}},
        pool_size=1,
        max_overflow=0,
        pool_timeout=2,
    )
    sessions = async_sessionmaker(engine)
    write_profile = text("INSERT INTO profile_updates (user_id) VALUES (:user_id)")
    try:
        with pytest.raises(RuntimeError, match="abort profile update"):
            async with sessions.begin() as session:
                reward = await reward_factory(session)
                await session.execute(write_profile, {"user_id": user_id})
                await reward.reward_profile(user_id)
                raise RuntimeError("abort profile update")

        assert not await pool.fetchval("SELECT EXISTS (SELECT 1 FROM profile_updates)")
        assert await credits.balance(student) == 0

        async with sessions.begin() as session:
            await session.execute(write_profile, {"user_id": user_id})
            reward = await reward_factory(session)
            await reward.reward_profile(user_id)
            await reward.reward_profile(user_id)

        assert await pool.fetchval("SELECT user_id FROM profile_updates") == user_id
        assert await credits.balance(student) == 22
        shared_reader.credit_parameters.assert_not_awaited()
        await assert_balanced(pool)
    finally:
        await engine.dispose()


async def test_rewards_boost_and_accepted_answer(allowance_context):
    pool, student = allowance_context
    asker, winner, question, request = UUID(student), uuid4(), uuid4(), uuid4()
    policy = CreditSettings()
    reader = SimpleNamespace(credit_parameters=AsyncMock(return_value=policy))
    credits = PostgresCredits(pool, reader)
    answer = Answer(uuid4(), winner, datetime.now(UTC))
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("INSERT INTO users VALUES ($1)", winner)
        await credits.reward_profile(conn, policy=policy, user_id=asker)
        assert await credits.reward_profile(conn, policy=policy, user_id=asker) == 10
        assert not await credits.reward_post(
            conn, policy=policy, post_id=uuid4(), author_id=asker, verified=False
        )
        assert (
            await credits.reward_post(
                conn, policy=policy, post_id=uuid4(), author_id=asker, verified=True
            )
            == 1
        )
        with pytest.raises(CreditError, match="own answer"):
            await credits.reward_upvote(
                conn, policy=policy, answer_id=answer.id, voter_id=winner, author_id=winner
            )
        for _ in range(2):
            await credits.reward_upvote(
                conn, policy=policy, answer_id=answer.id, voter_id=asker, author_id=winner
            )
            await credits.boost_question(
                conn,
                policy=policy,
                question_id=question,
                asker_id=asker,
                actor_id=asker,
                request_id=request,
                amount=5,
            )
        with pytest.raises(InsufficientCredits):
            await credits.boost_question(
                conn,
                policy=policy,
                question_id=question,
                asker_id=asker,
                actor_id=asker,
                request_id=uuid4(),
                amount=8,
            )
        for _ in range(2):
            await credits.settle_question(
                conn,
                policy=policy,
                question_id=question,
                asker_id=asker,
                actor_id=asker,
                answers=[answer],
                accepted=answer,
            )
    assert await credits.balance(student) == 6
    assert await credits.balance(str(winner)) == 12
    row = await pool.fetchrow(
        "SELECT event_key, amount, boost_payout_amount FROM credit_notification_outbox"
    )
    assert tuple(row) == (f"question-settled:{question}", 10, 5)
    await assert_balanced(pool)


async def test_reward_only_settlement_records_no_boost_payout(allowance_context):
    pool, student = allowance_context
    asker, answerer, question = UUID(student), uuid4(), uuid4()
    policy = CreditSettings()
    reader = SimpleNamespace(credit_parameters=AsyncMock(return_value=policy))
    credits = PostgresCredits(pool, reader)
    answer = Answer(uuid4(), answerer, datetime.now(UTC))
    async with pool.acquire() as connection, connection.transaction():
        await connection.execute("INSERT INTO users VALUES ($1)", answerer)
        for _ in range(2):
            await credits.settle_question(
                connection,
                policy=policy,
                question_id=question,
                asker_id=asker,
                actor_id=asker,
                answers=[answer],
                accepted=answer,
            )

    rows = await pool.fetch(
        "SELECT event_key, recipient_id, amount, boost_payout_amount FROM credit_notification_outbox"
    )
    assert [tuple(row) for row in rows] == [(f"question-settled:{question}", answerer, 5, 0)]
    assert await credits.balance(str(answerer)) == 5
    await assert_balanced(pool)


async def test_concurrent_boosts_cannot_overspend_the_same_balance(allowance_context):
    pool, student = allowance_context
    asker = UUID(student)
    policy = CreditSettings()
    reader = SimpleNamespace(credit_parameters=AsyncMock(return_value=policy))
    credits = PostgresCredits(pool, reader)
    async with pool.acquire() as connection, connection.transaction():
        await credits.reward_profile(connection, policy=policy, user_id=asker)

    async def boost(question_id, request_id):
        async with pool.acquire() as connection, connection.transaction():
            try:
                await credits.boost_question(
                    connection,
                    policy=policy,
                    question_id=question_id,
                    asker_id=asker,
                    actor_id=asker,
                    request_id=request_id,
                    amount=7,
                )
            except InsufficientCredits:
                return False
            return True

    assert sorted(await asyncio.gather(*(boost(uuid4(), uuid4()) for _ in range(2)))) == [
        False,
        True,
    ]
    assert await credits.balance(student) == 3
    assert await pool.fetchval("SELECT count(*) FROM credit_transactions WHERE kind = 'boost'") == 1
    assert (
        await pool.fetchval("SELECT sum(balance) FROM credit_accounts WHERE kind = 'escrow'") == 7
    )
    await assert_balanced(pool)


async def test_unanswered_question_refunds_multiple_boosts(allowance_context):
    pool, student = allowance_context
    asker, question = UUID(student), uuid4()
    policy = CreditSettings()
    reader = SimpleNamespace(credit_parameters=AsyncMock(return_value=policy))
    credits = PostgresCredits(pool, reader)
    async with pool.acquire() as conn, conn.transaction():
        await credits.reward_profile(conn, policy=policy, user_id=asker)
        for _ in range(2):
            await credits.boost_question(
                conn,
                policy=policy,
                question_id=question,
                asker_id=asker,
                actor_id=asker,
                request_id=uuid4(),
                amount=5,
            )
        await credits.settle_question(
            conn, policy=policy, question_id=question, asker_id=asker, actor_id=asker, answers=[]
        )
    assert await credits.balance(student) == 10
    assert not await pool.fetchval("SELECT count(*) FROM credit_notification_outbox")
    await assert_balanced(pool)


async def test_cv_adaptor_charges_only_for_confirmed_success(allowance_context):
    pool, student = allowance_context
    user = UUID(student)
    policy = CreditSettings()
    reader = SimpleNamespace(credit_parameters=AsyncMock(return_value=policy))
    credits = PostgresCredits(pool, reader)
    async with pool.acquire() as conn, conn.transaction():
        await credits.reward_profile(conn, policy=policy, user_id=user)
    reader.credit_parameters.return_value = CreditSettings(monthly_limit=1)
    runs = CVRunCredits(credits)
    ordinary = await runs.reserve(user, "ordinary", confirmed_cost=10)
    await runs.finish(ordinary, succeeded=True)
    assert await credits.balance(student) == 10
    with pytest.raises(PaidRunConfirmationRequired) as error:
        await runs.reserve(user, "extra", confirmed_cost=None)
    assert error.value.cost == 10
    paid = await runs.reserve(user, "extra", confirmed_cost=10)
    with pytest.raises(CVRunAlreadyStarted):
        await runs.reserve(user, "extra", confirmed_cost=10)
    await runs.finish(paid, succeeded=False)
    assert await credits.balance(student) == 10
    paid = await runs.reserve(user, "retry", confirmed_cost=10)
    await asyncio.gather(runs.finish(paid, succeeded=True), runs.finish(paid, succeeded=True))
    assert await credits.balance(student) == 0
    with pytest.raises(InsufficientCredits):
        await runs.reserve(user, "overdraw", confirmed_cost=10)
    reader.credit_parameters.return_value = CreditSettings(
        monthly_limit=1, extra_cv_adaptor_run_cost=0
    )
    zero_cost = await runs.reserve(user, "zero-cost", confirmed_cost=0)
    await runs.finish(zero_cost, succeeded=True)
    assert await credits.balance(student) == 0
    await assert_balanced(pool)


async def test_ai_search_and_paid_cv_run_share_quota_and_balance(allowance_context, make_ranker):
    pool, student = allowance_context
    user_id = UUID(student)
    policy = CreditSettings(monthly_limit=1)
    reader = SimpleNamespace(credit_parameters=AsyncMock(return_value=policy))
    credits = PostgresCredits(pool, reader)
    async with pool.acquire() as connection, connection.transaction():
        await credits.reward_profile(connection, policy=policy, user_id=user_id)

    opportunities, profile = student_world()
    eligibility = EligibilityService(
        InMemoryStore(opportunities, [profile.model_copy(update={"student_id": student})]),
        today=lambda: TODAY,
    )
    app = create_app(
        postgres_ai_search=PostgresAISearch(
            pool=pool,
            settings=credits.allowance_policy,
            credit_balance=credits.balance,
            eligibility=eligibility,
            summaries=FakeSummaries({student: "Skills: Python and PyTorch."}),
            switch=FakeSwitch(True),
            ranker=make_ranker(scores={"vision": 90, "nlp": 40}).ranker,
        ),
    )

    async def authenticate_student():
        return CurrentUser(id=user_id, role="student", verified=True)

    app.dependency_overrides[authenticate] = authenticate_student
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/ai-search/runs", json={"key": str(uuid4())})
        assert response.status_code == 200 and response.json()["outcome"] == "ok"
        options = await client.get("/credits/ai-allowance")
        assert options.json() == {
            "remaining_runs": 0,
            "credit_balance": 10,
            "extra_cv_adaptor_run_cost": 10,
            "can_buy_extra_cv_adaptor_run": True,
        }
        runs = CVRunCredits(credits)
        with pytest.raises(PaidRunConfirmationRequired):
            await runs.reserve(user_id, "paid-after-search", confirmed_cost=None)
        reservation = await runs.reserve(user_id, "paid-after-search", confirmed_cost=10)
        await runs.finish(reservation, succeeded=True)
        options = await client.get("/credits/ai-allowance")
        assert options.json()["credit_balance"] == 0
        assert options.json()["can_buy_extra_cv_adaptor_run"] is False

    await assert_balanced(pool)


async def test_database_rejects_unbalanced_credit_entries(allowance_context):
    pool, _ = allowance_context
    asyncpg = pytest.importorskip("asyncpg")
    async with pool.acquire() as conn:
        with pytest.raises(asyncpg.CheckViolationError, match="two balanced entries"):
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO credit_transactions VALUES ('broken', 'test', now())"
                )
                await conn.execute("INSERT INTO credit_entries VALUES ('broken', 'treasury', -1)")
    assert not await pool.fetchval(
        "SELECT EXISTS (SELECT 1 FROM credit_transactions WHERE event_key = 'broken')"
    )
