"""Read-only CV Adaptor preflight (WBS-4.1).

This service neither reserves credits nor authorizes AI dispatch.
The integrated workflow must revalidate the current account, CV,
consent, feature switch and price at the authoritative admission fence.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.ai_search.ports import FeatureSwitch
from app.auth.current_user import CurrentUser
from app.cv_adaptor.limits import validate_input_limits
from app.eligibility.models import Opportunity
from app.errors import ApiError


class AdaptationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    opportunity_id: UUID
    key: UUID
    confirmed_cost: int | None = Field(default=None, strict=True, ge=0)


@dataclass(frozen=True)
class CvReference:
    """Owner-bound metadata, never PDF contents or storage keys."""

    document_id: UUID
    owner_id: UUID
    consent_version: str
    consent_current: bool


class CurrentCvReader(Protocol):
    async def current_cv(self, student_id: UUID) -> CvReference | None: ...


class OpportunityReader(Protocol):
    async def visible_opportunity(
        self, student_id: UUID, opportunity_id: UUID
    ) -> Opportunity | None: ...


class CreditOptionsView(Protocol):
    @property
    def remaining_runs(self) -> int: ...

    @property
    def credit_balance(self) -> int: ...

    @property
    def extra_cv_adaptor_run_cost(self) -> int: ...

    @property
    def can_buy_extra_cv_adaptor_run(self) -> bool: ...


class CreditOptionsReader(Protocol):
    async def options(self, student_id: str) -> CreditOptionsView: ...


class PreflightOutcome(StrEnum):
    READY_ORDINARY = "ready_ordinary"
    READY_PAID = "ready_paid"
    SWITCH_OFF = "switch_off"
    NO_CV = "no_cv"
    CONSENT_REQUIRED = "consent_required"
    OPPORTUNITY_UNAVAILABLE = "opportunity_unavailable"
    NO_REQUIREMENTS = "no_requirements"
    INVALID_REQUIREMENTS = "invalid_requirements"
    CONFIRMATION_REQUIRED = "confirmation_required"
    INSUFFICIENT_CREDITS = "insufficient_credits"


@dataclass(frozen=True)
class PreflightResult:
    outcome: PreflightOutcome
    cv_document_id: UUID | None = None
    consent_version: str | None = None
    remaining_runs: int | None = None
    credit_balance: int | None = None
    extra_run_cost: int | None = None


def require_verified_actor(student: CurrentUser | None) -> CurrentUser:
    if student is None:
        raise ApiError(401, "not_authenticated", "Log in to continue.")
    if student.suspended:
        raise ApiError(403, "account_suspended", "This account is suspended.")
    if student.role != "student":
        raise ApiError(403, "forbidden", "Only students can adapt a CV.")
    if not student.verified:
        raise ApiError(403, "not_verified", "Verify your e-mail address first.")
    return student


class CvAdaptorPreflight:
    def __init__(
        self,
        *,
        switch: FeatureSwitch,
        cvs: CurrentCvReader,
        opportunities: OpportunityReader,
        credits: CreditOptionsReader,
    ) -> None:
        self.switch = switch
        self.cvs = cvs
        self.opportunities = opportunities
        self.credits = credits

    async def check(
        self,
        student: CurrentUser | None,
        request: AdaptationRequest,
    ) -> PreflightResult:
        student = require_verified_actor(student)

        enabled = await self.switch.is_on("cv_adaptor")

        if type(enabled) is not bool:
            raise ApiError(503, "not_configured", "CV Adaptor is unavailable.")

        if not enabled:
            return PreflightResult(PreflightOutcome.SWITCH_OFF)

        cv = await self.cvs.current_cv(student.id)

        if cv is None:
            return PreflightResult(PreflightOutcome.NO_CV)

        if cv.owner_id != student.id:
            raise ApiError(503, "not_configured", "CV Adaptor is unavailable.")

        if cv.consent_current is not True or not cv.consent_version:
            return PreflightResult(PreflightOutcome.CONSENT_REQUIRED)

        opportunity = await self.opportunities.visible_opportunity(
            student.id, request.opportunity_id
        )

        if (
            opportunity is None
            or opportunity.id != str(request.opportunity_id)
            or opportunity.status == "draft"
        ):
            return PreflightResult(PreflightOutcome.OPPORTUNITY_UNAVAILABLE)

        requirements = opportunity.requirements

        if not requirements:
            return PreflightResult(PreflightOutcome.NO_REQUIREMENTS)

        try:
            validate_input_limits("", requirements)

            if len({r.id for r in requirements}) != len(requirements):
                raise ValueError("Duplicate requirement identifiers.")
        except ValueError:
            return PreflightResult(PreflightOutcome.INVALID_REQUIREMENTS)

        quote = await self.credits.options(str(student.id))

        values = (
            quote.remaining_runs,
            quote.credit_balance,
            quote.extra_cv_adaptor_run_cost,
        )

        if (
            any(type(value) is not int or value < 0 for value in values)
            or type(quote.can_buy_extra_cv_adaptor_run) is not bool
        ):
            raise ApiError(503, "not_configured", "CV Adaptor is unavailable.")

        if quote.remaining_runs > 0:
            outcome = PreflightOutcome.READY_ORDINARY

        elif (
            not quote.can_buy_extra_cv_adaptor_run
            or quote.credit_balance < quote.extra_cv_adaptor_run_cost
        ):
            outcome = PreflightOutcome.INSUFFICIENT_CREDITS

        elif request.confirmed_cost != quote.extra_cv_adaptor_run_cost:
            outcome = PreflightOutcome.CONFIRMATION_REQUIRED

        else:
            outcome = PreflightOutcome.READY_PAID

        return PreflightResult(
            outcome=outcome,
            cv_document_id=cv.document_id,
            consent_version=cv.consent_version,
            remaining_runs=quote.remaining_runs,
            credit_balance=quote.credit_balance,
            extra_run_cost=quote.extra_cv_adaptor_run_cost,
        )
