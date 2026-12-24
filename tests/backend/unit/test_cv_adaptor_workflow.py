from dataclasses import dataclass, replace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.auth.current_user import CurrentUser
from app.cv_adaptor.workflow import (
    AdaptationRequest,
    CvAdaptorPreflight,
    CvReference,
    PreflightOutcome,
)
from app.eligibility.models import Opportunity, Requirement
from app.errors import ApiError


@dataclass
class Quote:
    remaining_runs: int = 2
    credit_balance: int = 30
    extra_cv_adaptor_run_cost: int = 10
    can_buy_extra_cv_adaptor_run: bool = True


class FakePorts:
    def __init__(self, student, opportunity_id):
        self.enabled = True
        self.calls = []
        self.cv = CvReference(
            document_id=uuid4(),
            owner_id=student.id,
            consent_version="a" * 64,
            consent_current=True,
        )
        self.opportunity = Opportunity(
            id=str(opportunity_id),
            title="Synthetic opportunity",
            description="Synthetic description",
            requirements=[
                Requirement(
                    id="python",
                    rule_type="skill",
                    threshold={"skill": "Python"},
                )
            ],
        )
        self.quote = Quote()

    async def is_on(self, feature):
        self.calls.append(("switch", feature))
        return self.enabled

    async def current_cv(self, student_id):
        self.calls.append(("cv", student_id))
        return self.cv

    async def visible_opportunity(self, student_id, opportunity_id):
        self.calls.append(("opportunity", student_id, opportunity_id))
        return self.opportunity

    async def options(self, student_id):
        self.calls.append(("credits", student_id))
        return self.quote


@pytest.fixture
def case():
    student = CurrentUser(id=uuid4(), role="student", verified=True)
    request = AdaptationRequest(opportunity_id=uuid4(), key=uuid4())
    ports = FakePorts(student, request.opportunity_id)
    service = CvAdaptorPreflight(
        switch=ports,
        cvs=ports,
        opportunities=ports,
        credits=ports,
    )
    return student, request, ports, service


async def test_ordinary_allowance_is_available(case):
    student, request, ports, service = case
    result = await service.check(student, request)

    assert result.outcome == PreflightOutcome.READY_ORDINARY
    assert result.cv_document_id == ports.cv.document_id
    assert result.remaining_runs == 2
    assert result.credit_balance == 30
    assert ports.calls == [
        ("switch", "cv_adaptor"),
        ("cv", student.id),
        ("opportunity", student.id, request.opportunity_id),
        ("credits", str(student.id)),
    ]


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"role": "owner"}, "forbidden"),
        ({"role": "admin"}, "forbidden"),
        ({"verified": False}, "not_verified"),
        ({"suspended": True}, "account_suspended"),
    ],
)
async def test_unauthorized_accounts_never_read_private_data(case, changes, code):
    student, request, ports, service = case

    with pytest.raises(ApiError) as error:
        await service.check(replace(student, **changes), request)

    assert error.value.code == code
    assert ports.calls == []


async def test_anonymous_request_is_denied(case):
    _, request, ports, service = case

    with pytest.raises(ApiError) as error:
        await service.check(None, request)

    assert error.value.status == 401
    assert ports.calls == []


async def test_disabled_feature_does_not_read_cv_or_credits(case):
    student, request, ports, service = case
    ports.enabled = False

    assert (await service.check(student, request)).outcome == PreflightOutcome.SWITCH_OFF

    assert ports.calls == [("switch", "cv_adaptor")]


async def test_invalid_switch_value_fails_closed(case):
    student, request, ports, service = case
    ports.enabled = None

    with pytest.raises(ApiError) as error:
        await service.check(student, request)

    assert error.value.status == 503
    assert len(ports.calls) == 1


async def test_missing_cv_does_not_read_opportunity_or_credits(case):
    student, request, ports, service = case
    ports.cv = None

    assert (await service.check(student, request)).outcome == PreflightOutcome.NO_CV

    assert len(ports.calls) == 2


async def test_stale_consent_prevents_admission(case):
    student, request, ports, service = case
    ports.cv = replace(ports.cv, consent_current=False)

    assert (await service.check(student, request)).outcome == PreflightOutcome.CONSENT_REQUIRED

    assert len(ports.calls) == 2


async def test_cross_account_cv_fails_closed(case):
    student, request, ports, service = case
    ports.cv = replace(ports.cv, owner_id=uuid4())

    with pytest.raises(ApiError) as error:
        await service.check(student, request)

    assert error.value.status == 503
    assert len(ports.calls) == 2


@pytest.mark.parametrize("variant", ["missing", "draft", "wrong_id"])
async def test_unavailable_opportunities_are_not_admitted(case, variant):
    student, request, ports, service = case

    if variant == "missing":
        ports.opportunity = None
    elif variant == "draft":
        ports.opportunity.status = "draft"
    else:
        ports.opportunity.id = str(uuid4())

    assert (
        await service.check(student, request)
    ).outcome == PreflightOutcome.OPPORTUNITY_UNAVAILABLE

    assert len(ports.calls) == 3


async def test_no_requirements_does_not_read_credits(case):
    student, request, ports, service = case
    ports.opportunity.requirements = []

    assert (await service.check(student, request)).outcome == PreflightOutcome.NO_REQUIREMENTS

    assert len(ports.calls) == 3


async def test_duplicate_requirements_are_rejected(case):
    student, request, ports, service = case
    ports.opportunity.requirements *= 2

    assert (await service.check(student, request)).outcome == PreflightOutcome.INVALID_REQUIREMENTS

    assert len(ports.calls) == 3


@pytest.mark.parametrize("confirmed_cost", [None, 10, 20])
async def test_paid_run_requires_confirmation_of_current_price(case, confirmed_cost):
    student, request, ports, service = case
    ports.quote = Quote(
        remaining_runs=0,
        extra_cv_adaptor_run_cost=20,
    )
    request = request.model_copy(update={"confirmed_cost": confirmed_cost})

    result = await service.check(student, request)

    expected = (
        PreflightOutcome.READY_PAID
        if confirmed_cost == 20
        else PreflightOutcome.CONFIRMATION_REQUIRED
    )
    assert result.outcome == expected
    assert result.extra_run_cost == 20


async def test_insufficient_balance_prevents_paid_run(case):
    student, request, ports, service = case
    ports.quote = Quote(
        remaining_runs=0,
        credit_balance=5,
        can_buy_extra_cv_adaptor_run=False,
    )

    result = await service.check(student, request)
    assert result.outcome == PreflightOutcome.INSUFFICIENT_CREDITS


async def test_invalid_credit_options_fail_closed(case):
    student, request, ports, service = case
    ports.quote.remaining_runs = -1

    with pytest.raises(ApiError) as error:
        await service.check(student, request)

    assert error.value.status == 503


@pytest.mark.parametrize("cost", [-1, True, 1.5, "10"])
def test_confirmation_cost_must_be_a_nonnegative_integer(cost):
    with pytest.raises(ValidationError):
        AdaptationRequest(
            opportunity_id=uuid4(),
            key=uuid4(),
            confirmed_cost=cost,
        )
