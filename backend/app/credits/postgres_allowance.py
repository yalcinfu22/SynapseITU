"""Persistent WBS-11.1 allowance for an asyncpg pool or connection."""

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from typing import Any, Protocol
from uuid import UUID, uuid4

from app.ai_search.ports import ReservationAlreadyClaimed
from app.credits.allowance import RESERVATION_LEASE, AllowancePolicy, CreditOptions


class AllowanceConnection(Protocol):
    async def fetchval(self, query: str, *args: Any) -> Any: ...


class PostgresAllowance:
    """Implements the same reserve, settle, release, and options API as InMemoryAllowance."""

    def __init__(
        self,
        connection: AllowanceConnection,
        settings: Callable[[], Awaitable[AllowancePolicy]],
        credit_balance: Callable[[str], Awaitable[int]],
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._connection = connection
        self._settings = settings
        self._credit_balance = credit_balance
        self._today = today
        self._now = now

    async def reserve(self, student_id: str, feature: str, key: str) -> str | None:
        policy = await self._settings()
        claim_id = uuid4()
        reservation = await self._connection.fetchval(
            "SELECT reserve_ai_allowance($1, $2, $3, $4, $5, $6, $7, $8)",
            UUID(student_id),
            self._today().replace(day=1),
            feature,
            key,
            policy.monthly_limit,
            claim_id,
            self._now(),
            RESERVATION_LEASE,
        )
        if reservation is None:
            return None
        # PostgreSQL returns our ID only when this call inserted the reservation.
        if reservation != claim_id:
            raise ReservationAlreadyClaimed
        return str(claim_id)

    async def _finish(self, reservation: str, *, settle: bool) -> None:
        try:
            reservation_id = UUID(reservation)
        except ValueError as error:
            raise KeyError(reservation) from error
        exists = await self._connection.fetchval(
            "SELECT finish_ai_allowance($1, $2)", reservation_id, settle
        )
        if not exists:
            raise KeyError(reservation)

    async def settle(self, reservation: str) -> None:
        await self._finish(reservation, settle=True)

    async def release(self, reservation: str) -> None:
        await self._finish(reservation, settle=False)

    async def options(self, student_id: str) -> CreditOptions:
        policy = await self._settings()
        balance = await self._credit_balance(student_id)
        # A reservation older than the lease belongs to a run that stopped: not counted.
        occupied = await self._connection.fetchval(
            """
            SELECT coalesce((
                SELECT used_count FROM ai_monthly_usage
                WHERE user_id = $1 AND month_start = $2
            ), 0)::bigint + (
                SELECT count(*) FROM ai_allowance_reservations
                WHERE user_id = $1 AND month_start = $2 AND state = 'reserved'
                  AND reserved_at > $3::timestamptz - $4::interval
            )
            """,
            UUID(student_id),
            self._today().replace(day=1),
            self._now(),
            RESERVATION_LEASE,
        )
        remaining = max(0, policy.monthly_limit - (occupied or 0))
        return CreditOptions(
            remaining_runs=remaining,
            credit_balance=balance,
            extra_cv_adaptor_run_cost=policy.extra_cv_adaptor_run_cost,
            can_buy_extra_cv_adaptor_run=(
                remaining == 0
                and policy.cv_adaptor_enabled
                and balance >= policy.extra_cv_adaptor_run_cost
            ),
        )
