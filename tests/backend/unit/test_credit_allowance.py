import asyncio
from datetime import date
from unittest import IsolatedAsyncioTestCase

from app.ai_search.ports import ReservationAlreadyClaimed
from app.credits.allowance import AllowancePolicy, CreditOptions, InMemoryAllowance


class Context:
    def __init__(self, limit: int = 1) -> None:
        self.policy = AllowancePolicy(monthly_limit=limit)
        self.today = date(2026, 11, 29)
        self.balances = {"alice": 12, "bob": 3}
        self.allowance = InMemoryAllowance(self.settings, self.balance, lambda: self.today)

    async def settings(self) -> AllowancePolicy:
        return self.policy

    async def balance(self, student_id: str) -> int:
        return self.balances[student_id]


class TestCreditAllowance(IsolatedAsyncioTestCase):
    async def test_shared_limit_and_idempotent_settlement(self):
        allowance = Context().allowance
        reservation = await allowance.reserve("alice", "ai_search", "request")
        assert reservation is not None
        with self.assertRaises(ReservationAlreadyClaimed):
            await allowance.reserve("alice", "ai_search", "request")
        assert await allowance.reserve("alice", "cv_adaptor", "request") is None
        await allowance.settle(reservation)
        await allowance.settle(reservation)
        await allowance.release(reservation)
        with self.assertRaises(ReservationAlreadyClaimed):
            await allowance.reserve("alice", "ai_search", "request")
        assert await allowance.options("alice") == CreditOptions(0, 12, 10, True)
        assert await allowance.options("bob") == CreditOptions(1, 3, 10, False)

    async def test_fallback_releases_capacity_and_retry_gets_a_fresh_hold(self):
        allowance = Context().allowance
        reservation = await allowance.reserve("alice", "ai_search", "request")
        assert reservation is not None
        await allowance.release(reservation)
        await allowance.release(reservation)
        await allowance.settle(reservation)
        assert (await allowance.options("alice")).remaining_runs == 1
        retry = await allowance.reserve("alice", "ai_search", "request")
        assert retry is not None and retry != reservation
        await allowance.release(reservation)
        assert await allowance.reserve("alice", "ai_search", "another-request") is None

    async def test_concurrent_reservations_do_not_exceed_limit(self):
        allowance = Context(limit=3).allowance
        holds = await asyncio.gather(
            *(allowance.reserve("alice", "ai_search", f"request-{index}") for index in range(12))
        )
        assert len({hold for hold in holds if hold is not None}) == 3
        assert (await allowance.options("alice")).remaining_runs == 0

    async def test_release_in_new_month_does_not_change_new_month_capacity(self):
        context = Context()
        allowance = context.allowance
        old = await allowance.reserve("alice", "ai_search", "old")
        assert old is not None
        context.today = date(2026, 12, 1)
        new = await allowance.reserve("alice", "ai_search", "new")
        assert new is not None
        await allowance.release(old)
        assert (await allowance.options("alice")).remaining_runs == 0

    async def test_read_options_uses_current_admin_settings_and_balance(self):
        context = Context()
        context.policy = AllowancePolicy(monthly_limit=0)
        assert await context.allowance.options("bob") == CreditOptions(0, 3, 10, False)
        context.policy = AllowancePolicy(monthly_limit=0, extra_cv_adaptor_run_cost=3)
        assert await context.allowance.options("bob") == CreditOptions(0, 3, 3, True)
        context.policy = AllowancePolicy(
            monthly_limit=0, extra_cv_adaptor_run_cost=3, cv_adaptor_enabled=False
        )
        assert await context.allowance.options("bob") == CreditOptions(0, 3, 3, False)
