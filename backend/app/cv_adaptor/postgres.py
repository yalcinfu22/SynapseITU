"""Transactional execution and bounded recovery for CV adaptations."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from asyncpg import Connection

from app.credits.cv_runs import CVRunCredits, PaidRunConfirmationRequired
from app.credits.ledger import InsufficientCredits
from app.credits.service import CreditSettings
from app.cv_adaptor.claims import (
    expired_claims,
    mark_dispatched,
    read_claim,
    remove_terminal_claim,
    save_claim,
)
from app.cv_adaptor.execution import (
    AdmissionReply,
    ExecutionOutcome,
    ExecutionResult,
    RequestIdentity,
    RunClaim,
    RunInputs,
)
from app.cv_adaptor.limits import validate_input_limits
from app.cv_adaptor.repository import insert_adaptation
from app.cv_adaptor.security import requirements_digest
from app.cv_adaptor.service import AdaptationResult
from app.cv_adaptor.workflow import PreflightOutcome, PreflightResult
from app.eligibility.models import Requirement
from app.errors import ApiError


@dataclass(frozen=True)
class RunContext:
    document_id: UUID
    consent_version: str
    requirements: tuple[Requirement, ...] = field(repr=False)


class ContextSource(Protocol):
    """Authoritative inputs read inside the caller's transaction."""

    async def policy(self, connection: Connection) -> CreditSettings: ...

    async def current(
        self, connection: Connection, identity: RequestIdentity
    ) -> RunContext | PreflightOutcome: ...

    async def read_text(self, connection: Connection, claim: RunClaim) -> str | None: ...


Transaction = Callable[[], AbstractAsyncContextManager[Connection]]


class PostgresRunStore:
    def __init__(
        self,
        transaction: Transaction,
        contexts: ContextSource,
        credits: CVRunCredits,
    ) -> None:
        self.transaction = transaction
        self.contexts = contexts
        self.credits = credits

    @staticmethod
    async def _lock_actor(connection: Connection, student_id: UUID) -> bool:
        row = await connection.fetchrow(
            """
            SELECT role, verified_at, suspended_at
            FROM users
            WHERE id = $1
            FOR NO KEY UPDATE
            """,
            student_id,
        )
        return (
            row is not None
            and row["role"] == "student"
            and row["verified_at"] is not None
            and row["suspended_at"] is None
        )

    @staticmethod
    def _denied(
        identity: RequestIdentity,
        outcome: PreflightOutcome,
        **details,
    ) -> AdmissionReply:
        return AdmissionReply(
            identity,
            ExecutionResult(
                ExecutionOutcome.NOT_ADMITTED,
                preflight=PreflightResult(outcome, **details),
            ),
        )

    async def _context(
        self, connection: Connection, identity: RequestIdentity
    ) -> RunContext | PreflightOutcome:
        context = await self.contexts.current(connection, identity)

        if isinstance(context, PreflightOutcome):
            return context

        if not context.requirements:
            return PreflightOutcome.NO_REQUIREMENTS

        try:
            validate_input_limits("", context.requirements)
            if len({r.id for r in context.requirements}) != len(context.requirements):
                raise ValueError("Duplicate requirements")
        except ValueError:
            return PreflightOutcome.INVALID_REQUIREMENTS

        return context

    async def admit(
        self,
        identity: RequestIdentity,
        *,
        confirmed_cost: int | None,
    ) -> RunClaim | AdmissionReply:
        async with self.transaction() as connection:
            if not await self._lock_actor(connection, identity.student_id):
                raise ApiError(403, "forbidden", "CV Adaptor access denied.")

            existing = await connection.fetchrow(
                """
                SELECT id, state
                FROM credit_cv_runs
                WHERE user_id = $1 AND request_key = $2
                """,
                identity.student_id,
                str(identity.key),
            )

            if existing is not None:
                if existing["state"] == "succeeded":
                    adaptation_id = await connection.fetchval(
                        """
                        SELECT id FROM cv_adaptations
                        WHERE credit_run_id = $1
                          AND student_id = $2
                          AND opportunity_id = $3
                        """,
                        existing["id"],
                        identity.student_id,
                        identity.opportunity_id,
                    )
                    if adaptation_id is not None:
                        return AdmissionReply(
                            identity,
                            ExecutionResult(
                                ExecutionOutcome.COMPLETED,
                                adaptation_id=adaptation_id,
                            ),
                        )

                if existing["state"] == "reserved":
                    snapshot = await read_claim(connection, existing["id"])
                    if snapshot is not None and snapshot.claim.identity == identity:
                        return AdmissionReply(
                            identity, ExecutionResult(ExecutionOutcome.IN_PROGRESS)
                        )

                raise ApiError(409, "adaptation_context_changed", "Create a new adaptation.")

            policy = await self.contexts.policy(connection)

            if not policy.cv_adaptor_enabled:
                return self._denied(identity, PreflightOutcome.SWITCH_OFF)

            context = await self._context(connection, identity)

            if isinstance(context, PreflightOutcome):
                return self._denied(identity, context)

            try:
                run_id = await self.credits.reserve_in_transaction(
                    connection,
                    identity.student_id,
                    str(identity.key),
                    settings=policy,
                    confirmed_cost=confirmed_cost,
                )
            except (PaidRunConfirmationRequired, InsufficientCredits) as error:
                balance = (
                    await connection.fetchval(
                        "SELECT balance FROM credit_accounts WHERE user_id = $1",
                        identity.student_id,
                    )
                    or 0
                )
                cost = policy.extra_cv_adaptor_run_cost
                outcome = (
                    PreflightOutcome.INSUFFICIENT_CREDITS
                    if isinstance(error, InsufficientCredits) or balance < cost
                    else PreflightOutcome.CONFIRMATION_REQUIRED
                )
                return self._denied(
                    identity,
                    outcome,
                    cv_document_id=context.document_id,
                    consent_version=context.consent_version,
                    remaining_runs=0,
                    credit_balance=balance,
                    extra_run_cost=cost,
                )

            claim = RunClaim(
                identity,
                run_id,
                context.document_id,
                context.consent_version,
                requirements_digest(context.requirements),
            )

            if not await save_claim(connection, claim):
                raise ApiError(409, "adaptation_context_changed", "Create a new adaptation.")

            return claim

    async def _matching_context(self, connection: Connection, claim: RunClaim) -> RunContext | None:
        if not (await self.contexts.policy(connection)).cv_adaptor_enabled:
            return None

        context = await self._context(connection, claim.identity)

        if isinstance(context, PreflightOutcome):
            return None

        if (
            context.document_id != claim.cv_document_id
            or context.consent_version != claim.consent_version
            or requirements_digest(context.requirements) != claim.requirements_digest
        ):
            return None

        return context

    async def inputs(self, claim: RunClaim) -> RunInputs | None:
        async with self.transaction() as connection:
            if not await self._lock_actor(connection, claim.identity.student_id):
                return None

            snapshot = await read_claim(connection, claim.run_id)

            if (
                snapshot is None
                or snapshot.claim != claim
                or snapshot.expired
                or snapshot.dispatched
            ):
                return None

            context = await self._matching_context(connection, claim)
            if context is None:
                return None

            cv_text = await self.contexts.read_text(connection, claim)
            if cv_text is None:
                return None

            return RunInputs(
                claim.identity,
                claim.cv_document_id,
                claim.consent_version,
                cv_text,
                context.requirements,
            )

    async def authorize_dispatch(self, claim: RunClaim) -> bool:
        async with self.transaction() as connection:
            if not await self._lock_actor(connection, claim.identity.student_id):
                return False

            snapshot = await read_claim(connection, claim.run_id)

            if (
                snapshot is None
                or snapshot.claim != claim
                or snapshot.expired
                or snapshot.dispatched
            ):
                return False

            if await self._matching_context(connection, claim) is None:
                return False

            return await mark_dispatched(connection, claim)

    async def _settle(self, connection: Connection, claim: RunClaim, *, succeeded: bool) -> None:
        expected = "succeeded" if succeeded else "failed"
        state = await self.credits.finish_in_transaction(
            connection, claim.run_id, succeeded=succeeded
        )

        if state != expected:
            raise RuntimeError("Unexpected credit settlement state")

        if not await remove_terminal_claim(connection, claim.run_id):
            raise RuntimeError("Terminal claim was not removed")

    async def complete(self, claim: RunClaim, result: AdaptationResult) -> UUID | None:
        async with self.transaction() as connection:
            active = await self._lock_actor(connection, claim.identity.student_id)
            snapshot = await read_claim(connection, claim.run_id)

            if snapshot is None or snapshot.claim != claim:
                return None

            if (
                not active
                or not snapshot.dispatched
                or snapshot.expired
                or await self._matching_context(connection, claim) is None
            ):
                await self._settle(connection, claim, succeeded=False)
                return None

            adaptation_id = await insert_adaptation(connection, claim, result)

            await self._settle(connection, claim, succeeded=adaptation_id is not None)

            return adaptation_id

    async def abort(self, claim: RunClaim) -> None:
        async with self.transaction() as connection:
            await self._lock_actor(connection, claim.identity.student_id)
            snapshot = await read_claim(connection, claim.run_id)

            if snapshot is None or snapshot.claim != claim:
                return

            # A dispatched request may still be running remotely.
            # Keep its reservation until the bounded recovery lease expires.
            if snapshot.dispatched and not snapshot.expired:
                return

            await self._settle(connection, claim, succeeded=False)

    async def recover_expired(self, *, limit: int = 50) -> int:
        async with self.transaction() as connection:
            candidates = await expired_claims(connection, limit=limit)

        recovered = 0

        for run_id in candidates:
            async with self.transaction() as connection:
                owner = await connection.fetchval(
                    "SELECT student_id FROM cv_adaptor_claims WHERE run_id = $1",
                    run_id,
                )

                if owner is None:
                    continue

                await self._lock_actor(connection, owner)
                snapshot = await read_claim(connection, run_id)

                if snapshot is None or not snapshot.expired:
                    continue

                await self._settle(connection, snapshot.claim, succeeded=False)
                recovered += 1

        return recovered
