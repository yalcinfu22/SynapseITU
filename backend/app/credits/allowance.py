"""Development implementation of the shared monthly allowance (WBS-11.1)."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from threading import Lock
from typing import Literal
from uuid import uuid4

from app.ai_search.ports import ReservationAlreadyClaimed


@dataclass(frozen=True)
class AllowancePolicy:
    monthly_limit: int = 10
    extra_cv_adaptor_run_cost: int = 10
    cv_adaptor_enabled: bool = True

    def __post_init__(self) -> None:
        if self.monthly_limit < 0 or self.extra_cv_adaptor_run_cost < 0:
            raise ValueError("AI allowance settings must be nonnegative")


@dataclass(frozen=True)
class CreditOptions:
    remaining_runs: int
    credit_balance: int
    extra_cv_adaptor_run_cost: int
    can_buy_extra_cv_adaptor_run: bool


@dataclass
class _Reservation:
    student_id: str
    month: date
    state: Literal["reserved", "settled", "released"] = "reserved"


class InMemoryAllowance:
    """One shared allowance across features, for local use and integration tests."""

    def __init__(
        self,
        settings: Callable[[], Awaitable[AllowancePolicy]],
        credit_balance: Callable[[str], Awaitable[int]],
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
    ) -> None:
        self._settings = settings
        self._credit_balance = credit_balance
        self._today = today
        self._lock = Lock()
        self._requests: dict[tuple[str, str, str], str] = {}
        self._reservations: dict[str, _Reservation] = {}
        self._used_or_held: dict[tuple[str, date], int] = {}

    async def reserve(self, student_id: str, feature: str, key: str) -> str | None:
        policy = await self._settings()
        request = (student_id, feature, key)
        with self._lock:
            existing = self._requests.get(request)
            if existing is not None and self._reservations[existing].state != "released":
                raise ReservationAlreadyClaimed

            month = self._today().replace(day=1)
            bucket = (student_id, month)
            used_or_held = self._used_or_held.get(bucket, 0)
            if used_or_held >= policy.monthly_limit:
                return None

            reservation = str(uuid4())
            self._requests[request] = reservation
            self._reservations[reservation] = _Reservation(student_id, month)
            self._used_or_held[bucket] = used_or_held + 1
            return reservation

    async def settle(self, reservation: str) -> None:
        with self._lock:
            run = self._reservations[reservation]
            if run.state == "reserved":
                run.state = "settled"

    async def release(self, reservation: str) -> None:
        with self._lock:
            run = self._reservations[reservation]
            if run.state == "reserved":
                run.state = "released"
                self._used_or_held[run.student_id, run.month] -= 1

    async def options(self, student_id: str) -> CreditOptions:
        policy = await self._settings()
        credit_balance = await self._credit_balance(student_id)
        with self._lock:
            month = self._today().replace(day=1)
            remaining = max(
                0, policy.monthly_limit - self._used_or_held.get((student_id, month), 0)
            )
        return CreditOptions(
            remaining_runs=remaining,
            credit_balance=credit_balance,
            extra_cv_adaptor_run_cost=policy.extra_cv_adaptor_run_cost,
            can_buy_extra_cv_adaptor_run=(
                remaining == 0
                and policy.cv_adaptor_enabled
                and credit_balance >= policy.extra_cv_adaptor_run_cost
            ),
        )
