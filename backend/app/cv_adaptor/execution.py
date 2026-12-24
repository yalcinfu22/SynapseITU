"""CV Adaptor execution coordination.

The store is an authoritative transaction boundary, not a second
credit ledger. No database transaction may span model generation.
"""

from asyncio import CancelledError
from contextlib import suppress
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from app.auth.current_user import CurrentUser
from app.cv_adaptor.limits import validate_input_limits
from app.cv_adaptor.security import requirements_digest
from app.cv_adaptor.service import AdaptationResult, CvAdaptorService
from app.cv_adaptor.workflow import (
    AdaptationRequest,
    PreflightOutcome,
    PreflightResult,
    require_verified_actor,
)
from app.eligibility.models import Requirement
from app.errors import ApiError


class ExecutionOutcome(StrEnum):
    COMPLETED = "completed"
    IN_PROGRESS = "in_progress"
    NOT_ADMITTED = "not_admitted"
    CONTEXT_CHANGED = "context_changed"


@dataclass(frozen=True)
class RequestIdentity:
    student_id: UUID
    key: UUID
    opportunity_id: UUID


@dataclass(frozen=True)
class RunClaim:
    identity: RequestIdentity
    run_id: UUID
    cv_document_id: UUID
    consent_version: str
    requirements_digest: str


@dataclass(frozen=True)
class RunInputs:
    identity: RequestIdentity
    cv_document_id: UUID
    consent_version: str
    cv_text: str = field(repr=False)
    requirements: tuple[Requirement, ...] = field(repr=False)


@dataclass(frozen=True)
class ExecutionResult:
    outcome: ExecutionOutcome
    adaptation_id: UUID | None = None
    preflight: PreflightResult | None = None


@dataclass(frozen=True)
class AdmissionReply:
    identity: RequestIdentity
    result: ExecutionResult


class RunStore(Protocol):
    """Contracts to be implemented by real database adapters."""

    async def admit(
        self,
        identity: RequestIdentity,
        *,
        confirmed_cost: int | None,
    ) -> RunClaim | AdmissionReply:
        """Revalidate policy; atomically claim and reserve, or replay.

        Reconciliation must cover interruption after a commit but
        before the caller receives its claim.
        """
        ...

    async def inputs(self, claim: RunClaim) -> RunInputs | None:
        """Load authorized current inputs privately, without dispatch."""
        ...

    async def authorize_dispatch(self, claim: RunClaim) -> bool:
        """Revalidate and record durable permission before model I/O."""
        ...

    async def complete(
        self,
        claim: RunClaim,
        result: AdaptationResult,
    ) -> UUID | None:
        """Atomically persist and settle once, with a fresh context check.

        None means stale completion was refused and its accounting
        obligation was reconciled in the authoritative transaction.
        """
        ...

    async def abort(self, claim: RunClaim) -> None:
        """Idempotently reconcile failure without undoing settled success.

        Keep unresolved dispatch and erasure obligations tracked.
        """
        ...


class _ContextChanged(Exception):
    pass


class CvAdaptorExecution:
    def __init__(
        self,
        *,
        store: RunStore,
        generator: CvAdaptorService,
    ) -> None:
        self.store = store
        self.generator = generator

    async def _abort(self, claim: RunClaim) -> None:
        try:
            await self.store.abort(claim)
        except Exception:
            raise ApiError(
                503,
                "adaptation_reconciliation_pending",
                "The adaptation outcome is being reconciled.",
            ) from None

    async def run(
        self,
        student: CurrentUser | None,
        request: AdaptationRequest,
    ) -> ExecutionResult:
        student = require_verified_actor(student)
        identity = RequestIdentity(student.id, request.key, request.opportunity_id)

        admitted = await self.store.admit(
            identity,
            confirmed_cost=request.confirmed_cost,
        )

        if admitted.identity != identity:
            raise ApiError(503, "adaptation_unavailable", "CV Adaptor is unavailable.")

        if isinstance(admitted, AdmissionReply):
            result = admitted.result

            if result.outcome == ExecutionOutcome.COMPLETED:
                valid = isinstance(result.adaptation_id, UUID) and result.preflight is None
            elif result.outcome == ExecutionOutcome.IN_PROGRESS:
                valid = result.adaptation_id is None and result.preflight is None
            elif result.outcome == ExecutionOutcome.NOT_ADMITTED:
                valid = (
                    result.adaptation_id is None
                    and result.preflight is not None
                    and result.preflight.outcome
                    not in {
                        PreflightOutcome.READY_ORDINARY,
                        PreflightOutcome.READY_PAID,
                    }
                )
            else:
                valid = False

            if not valid:
                raise ApiError(503, "adaptation_unavailable", "CV Adaptor is unavailable.")

            return result

        claim = admitted

        try:
            inputs = await self.store.inputs(claim)

            if (
                inputs is None
                or inputs.identity != identity
                or inputs.cv_document_id != claim.cv_document_id
                or inputs.consent_version != claim.consent_version
                or not inputs.requirements
            ):
                raise _ContextChanged()

            try:
                validate_input_limits(inputs.cv_text, inputs.requirements)

                if requirements_digest(inputs.requirements) != claim.requirements_digest:
                    raise _ContextChanged()
            except ValueError:
                raise _ContextChanged() from None

            async def before_dispatch() -> None:
                if await self.store.authorize_dispatch(claim) is not True:
                    raise _ContextChanged()

            generated = await self.generator.generate(
                inputs.cv_text,
                inputs.requirements,
                before_dispatch=before_dispatch,
            )

            adaptation_id = await self.store.complete(claim, generated)

            if adaptation_id is None:
                return ExecutionResult(ExecutionOutcome.CONTEXT_CHANGED)

            if not isinstance(adaptation_id, UUID):
                raise ValueError("Invalid completion identifier")

            return ExecutionResult(
                ExecutionOutcome.COMPLETED,
                adaptation_id=adaptation_id,
            )

        except _ContextChanged:
            await self._abort(claim)
            return ExecutionResult(ExecutionOutcome.CONTEXT_CHANGED)

        except CancelledError:
            # Durable obligations remain with the store.
            with suppress(Exception):
                await self.store.abort(claim)
            raise

        except Exception:
            await self._abort(claim)
            raise ApiError(503, "adaptation_unavailable", "CV Adaptor is unavailable.") from None
