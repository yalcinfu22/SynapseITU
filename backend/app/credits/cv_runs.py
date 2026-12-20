"""Reserve, charge, or refund credits for a confirmed CV Adaptor run (FR-60)."""

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from app.credits.ledger import CreditError, Transfer, escrow_account, post_transfer, user_account
from app.credits.service import CreditSettings, PostgresCredits


class PaidRunConfirmationRequired(CreditError):
    def __init__(self, cost: int) -> None:
        super().__init__(f"Confirm the extra CV Adaptor run for {cost} credits")
        self.cost = cost


class CVRunAlreadyStarted(CreditError):
    pass


class CVRunCredits:
    def __init__(
        self, credits: PostgresCredits, today: Callable[[], date] = lambda: datetime.now(UTC).date()
    ) -> None:
        self.credits = credits
        self.pool = credits.pool
        self.today = today

    async def reserve(self, user_id: UUID, request_key: str, *, confirmed_cost: int | None) -> UUID:
        settings = await self.credits.settings()
        async with self.pool.acquire() as connection, connection.transaction():
            return await self.reserve_in_transaction(
                connection,
                user_id,
                request_key,
                settings=settings,
                confirmed_cost=confirmed_cost,
            )

    async def reserve_in_transaction(
        self,
        connection,
        user_id: UUID,
        request_key: str,
        *,
        settings: CreditSettings,
        confirmed_cost: int | None,
    ) -> UUID:
        """Reserve using the caller's transaction and policy snapshot."""

        if not connection.is_in_transaction():
            raise CreditError("CV credit reservation requires a transaction")

        async with connection.transaction():
            await connection.fetchval(
                "SELECT id FROM users WHERE id = $1 FOR NO KEY UPDATE", user_id
            )
            if not settings.cv_adaptor_enabled:
                raise CreditError("The CV Adaptor is disabled")
            if await connection.fetchval(
                "SELECT id FROM credit_cv_runs WHERE user_id = $1 AND request_key = $2",
                user_id,
                request_key,
            ):
                raise CVRunAlreadyStarted("This CV Adaptor request already has a run")

            run_id = uuid4()
            quota_id = await connection.fetchval(
                "SELECT reserve_ai_allowance($1, $2, 'cv_adaptor', $3, $4, $5)",
                user_id,
                self.today().replace(day=1),
                request_key,
                settings.monthly_limit,
                uuid4(),
            )
            escrow = None
            cost = 0
            if quota_id is None:
                cost = settings.extra_cv_adaptor_run_cost
                if confirmed_cost != cost:
                    raise PaidRunConfirmationRequired(cost)
                if cost:
                    account = await user_account(connection, user_id)
                    escrow = await escrow_account(connection, f"cv-run:{run_id}")
                    await post_transfer(
                        connection, Transfer(f"cv-hold:{run_id}", "cv_hold", account, escrow, cost)
                    )
            await connection.execute(
                "INSERT INTO credit_cv_runs (id, user_id, request_key, quota_id, escrow_key, cost) "
                "VALUES ($1, $2, $3, $4, $5, $6)",
                run_id,
                user_id,
                request_key,
                quota_id,
                escrow,
                cost,
            )
            return run_id

    async def finish(self, run_id: UUID, *, succeeded: bool) -> None:
        async with self.pool.acquire() as connection, connection.transaction():
            await self.finish_in_transaction(connection, run_id, succeeded=succeeded)

    async def finish_in_transaction(
        self,
        connection,
        run_id: UUID,
        *,
        succeeded: bool,
    ) -> str:
        """Settle inside the caller's transaction and return the actual state."""

        if not connection.is_in_transaction():
            raise CreditError("CV credit settlement requires a transaction")

        async with connection.transaction():
            row = await connection.fetchrow(
                "SELECT * FROM credit_cv_runs WHERE id = $1 FOR UPDATE", run_id
            )
            if row is None:
                raise CreditError("CV Adaptor reservation not found")
            if row["state"] != "reserved":
                return row["state"]
            if row["quota_id"] is not None:
                await connection.fetchval(
                    "SELECT finish_ai_allowance($1, $2)", row["quota_id"], succeeded
                )
            elif row["escrow_key"] is not None:
                target = "treasury" if succeeded else await user_account(connection, row["user_id"])
                await post_transfer(
                    connection,
                    Transfer(
                        f"cv-finish:{run_id}",
                        "cv_charge" if succeeded else "cv_refund",
                        row["escrow_key"],
                        target,
                        row["cost"],
                    ),
                )
            await connection.execute(
                "UPDATE credit_cv_runs SET state = $2 WHERE id = $1",
                run_id,
                "succeeded" if succeeded else "failed",
            )

            return "succeeded" if succeeded else "failed"

    async def run[T](
        self,
        user_id: UUID,
        request_key: str,
        operation: Callable[[], Awaitable[T]],
        *,
        confirmed_cost: int | None = None,
    ) -> T:
        run_id = await self.reserve(user_id, request_key, confirmed_cost=confirmed_cost)
        succeeded = False
        try:
            result = await operation()
            succeeded = True
            return result
        finally:
            await self.finish(run_id, succeeded=succeeded)
