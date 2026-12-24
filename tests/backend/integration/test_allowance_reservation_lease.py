"""The lease of an AI allowance reservation (WBS-11.1) on PostgreSQL.

A run reserves one run of the month before its work. When the process stops in the middle
of the run, no code settles or releases that reservation. A reservation that is not finished
15 minutes after it was made belongs to such a run: the next reservation of the same student
releases it, and the runs that are left do not count it. The clock is given; no test sleeps.

    docker compose up -d --wait db
    cd backend
    SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest \
        ../tests/backend/integration/test_allowance_reservation_lease.py
"""

import asyncio
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import asyncpg
import pytest
from ai_search_fakes import TODAY, FakeSummaries, FakeSwitch, student_world
from postgres import add_user, alembic, drop_database, new_database, query, requires_postgres, url

from app.ai_search.ranking import FEATURE
from app.ai_search.service import AISearchService, Outcome
from app.credits.allowance import RESERVATION_LEASE, AllowancePolicy
from app.credits.postgres_allowance import PostgresAllowance
from app.eligibility.service import EligibilityService, InMemoryStore

pytestmark = [requires_postgres, pytest.mark.anyio]

START = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="module")
def database():
    name = new_database()
    try:
        yield name
    finally:
        drop_database(name)


@pytest.fixture
async def pool(database):
    async with asyncpg.create_pool(url(database), min_size=2, max_size=4) as pool:
        yield pool


def student(database: str) -> str:
    user_id = uuid4()
    add_user(database, user_id, role="student")
    return str(user_id)


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def allowance(pool, clock: Clock, limit: int = 1) -> PostgresAllowance:
    async def settings() -> AllowancePolicy:
        return AllowancePolicy(monthly_limit=limit)

    async def balance(_student: str) -> int:
        return 0

    return PostgresAllowance(pool, settings, balance, lambda: clock().date(), clock)


async def month(pool, user: str, month_start: date) -> tuple[int, int]:
    row = await pool.fetchrow(
        "SELECT reserved_count, used_count FROM ai_monthly_usage "
        "WHERE user_id = $1::uuid AND month_start = $2",
        user,
        month_start,
    )
    return (row["reserved_count"], row["used_count"]) if row else (0, 0)


async def state(pool, reservation: str) -> str:
    return await pool.fetchval(
        "SELECT state FROM ai_allowance_reservations WHERE id = $1::uuid", reservation
    )


async def test_a_reservation_older_than_the_lease_is_released_by_the_next_reserve(database, pool):
    user, clock = student(database), Clock(START)
    store = allowance(pool, clock)
    dead = await store.reserve(user, "ai_search", "run-that-died")
    assert dead is not None

    clock.now = START + RESERVATION_LEASE + timedelta(minutes=1)
    fresh = await store.reserve(user, "ai_search", "next-run")

    assert fresh is not None
    assert await state(pool, dead) == "released"
    assert await month(pool, user, START.date().replace(day=1)) == (1, 0)


async def test_a_reservation_younger_than_the_lease_still_holds_the_run(database, pool):
    user, clock = student(database), Clock(START)
    store = allowance(pool, clock)
    live = await store.reserve(user, "ai_search", "run-in-progress")

    clock.now = START + RESERVATION_LEASE - timedelta(seconds=1)

    assert await store.reserve(user, "ai_search", "second-run") is None
    assert await state(pool, live) == "reserved"


async def test_a_reservation_exactly_at_the_lease_is_released(database, pool):
    user, clock = student(database), Clock(START)
    store = allowance(pool, clock)
    dead = await store.reserve(user, "ai_search", "run-that-died")

    clock.now = START + RESERVATION_LEASE

    assert await store.reserve(user, "ai_search", "next-run") is not None
    assert await state(pool, dead) == "released"


async def test_options_count_a_live_reservation_and_not_a_stale_one(database, pool):
    user, clock = student(database), Clock(START)
    store = allowance(pool, clock, limit=3)
    await store.reserve(user, "ai_search", "run-that-died")
    clock.now = START + timedelta(minutes=10)
    await store.reserve(user, "ai_search", "run-in-progress")

    clock.now = START + RESERVATION_LEASE + timedelta(minutes=1)

    # The first run died; the second one still holds a run; one run is free.
    assert (await store.options(user)).remaining_runs == 2


async def test_the_request_key_of_a_stale_reservation_can_be_used_again(database, pool):
    user, clock = student(database), Clock(START)
    store = allowance(pool, clock)
    dead = await store.reserve(user, "ai_search", "same-request")

    clock.now = START + RESERVATION_LEASE + timedelta(minutes=1)
    again = await store.reserve(user, "ai_search", "same-request")

    assert again is not None and again != dead


async def test_a_late_settle_of_a_released_reservation_counts_nothing(database, pool):
    user, clock = student(database), Clock(START)
    store = allowance(pool, clock)
    slow = await store.reserve(user, "ai_search", "slow-run")
    clock.now = START + RESERVATION_LEASE + timedelta(minutes=1)
    fresh = await store.reserve(user, "ai_search", "next-run")
    assert fresh is not None

    await store.settle(slow)

    assert await state(pool, slow) == "released"
    assert await month(pool, user, START.date().replace(day=1)) == (1, 0)


async def test_a_stale_reservation_of_another_student_stays(database, pool):
    first, second, clock = student(database), student(database), Clock(START)
    store = allowance(pool, clock)
    other = await store.reserve(second, "ai_search", "run-of-the-other-student")

    clock.now = START + RESERVATION_LEASE + timedelta(minutes=1)
    assert await store.reserve(first, "ai_search", "run") is not None

    assert await state(pool, other) == "reserved"
    assert await month(pool, second, START.date().replace(day=1)) == (1, 0)


async def test_a_stale_reservation_of_the_last_month_lowers_the_count_of_that_month(database, pool):
    user = student(database)
    clock = Clock(datetime(2026, 11, 30, 23, 40, tzinfo=UTC))
    store = allowance(pool, clock)
    dead = await store.reserve(user, "ai_search", "november-run")

    clock.now = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
    assert await store.reserve(user, "ai_search", "december-run") is not None

    assert await state(pool, dead) == "released"
    assert await month(pool, user, date(2026, 11, 1)) == (0, 0)
    assert await month(pool, user, date(2026, 12, 1)) == (1, 0)


async def test_settled_and_released_reservations_never_change(database, pool):
    user, clock = student(database), Clock(START)
    store = allowance(pool, clock, limit=3)
    settled = await store.reserve(user, "ai_search", "settled")
    await store.settle(settled)
    released = await store.reserve(user, "ai_search", "released")
    await store.release(released)

    clock.now = START + RESERVATION_LEASE + timedelta(minutes=1)
    assert await store.reserve(user, "ai_search", "next") is not None

    assert await state(pool, settled) == "settled"
    assert await state(pool, released) == "released"
    assert await month(pool, user, START.date().replace(day=1)) == (1, 1)


async def test_two_reserves_at_the_same_time_release_a_stale_reservation_once(database, pool):
    user, clock = student(database), Clock(START)
    stores = [allowance(pool, clock), allowance(pool, clock)]
    await stores[0].reserve(user, "ai_search", "run-that-died")

    clock.now = START + RESERVATION_LEASE + timedelta(minutes=1)
    claims = await asyncio.gather(
        stores[0].reserve(user, "ai_search", "first"),
        stores[1].reserve(user, "ai_search", "second"),
    )

    # The limit is 1: one of the two gets the run that the dead run held.
    assert sum(claim is not None for claim in claims) == 1
    assert await month(pool, user, START.date().replace(day=1)) == (1, 0)


async def test_most_fitting_ranks_again_after_a_run_that_died(database, pool, make_ranker):
    user, clock = student(database), Clock(START)
    store = allowance(pool, clock)
    opportunities, profile = student_world()
    search = AISearchService(
        eligibility=EligibilityService(
            InMemoryStore(opportunities, [profile.model_copy(update={"student_id": user})]),
            today=lambda: TODAY,
        ),
        summaries=FakeSummaries({user: "Skills: Python and PyTorch."}),
        switch=FakeSwitch(True),
        allowance=store,
        ranker=make_ranker(scores={"vision": 90, "nlp": 40}).ranker,
    )
    # The process of this run stopped after the reservation: no settle, no release.
    assert await store.reserve(user, FEATURE, "run-that-died") is not None

    clock.now = START + timedelta(minutes=16)
    result = await search.run(user, "next-run")

    assert result.outcome is Outcome.OK
    # One run used (the ranking), not two.
    assert await month(pool, user, START.date().replace(day=1)) == (0, 1)


def test_the_old_call_with_six_arguments_works_after_up_down_and_up():
    name = new_database()
    try:
        for step in ("up", "down", "up again"):
            if step == "down":
                alembic(name, "downgrade", "-1")
            elif step == "up again":
                alembic(name, "upgrade", "head")
            [functions] = query(
                name, "SELECT count(*) AS n FROM pg_proc WHERE proname = 'reserve_ai_allowance'"
            )
            assert functions["n"] == 1, step
            user = uuid4()
            add_user(name, user, role="student")
            [row] = query(
                name,
                "SELECT reserve_ai_allowance($1, $2, 'cv_adaptor', $3, 1, $4) AS id",
                user,
                date(2026, 12, 1),
                f"request-{step}",
                uuid4(),
            )
            assert row["id"] is not None, step
            [row] = query(name, "SELECT finish_ai_allowance($1, true) AS ok", row["id"])
            assert row["ok"] is True, step
    finally:
        drop_database(name)
