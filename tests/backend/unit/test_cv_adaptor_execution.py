"""Synthetic execution coordinator regression tests."""

import json
from asyncio import CancelledError
from dataclasses import replace
from uuid import uuid4

import pytest

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.auth.current_user import CurrentUser
from app.cv_adaptor.execution import (
    AdmissionReply,
    CvAdaptorExecution,
    ExecutionOutcome,
    ExecutionResult,
    RequestIdentity,
    RunClaim,
    RunInputs,
)
from app.cv_adaptor.security import requirements_digest
from app.cv_adaptor.service import CvAdaptorService
from app.cv_adaptor.workflow import (
    AdaptationRequest,
    PreflightOutcome,
    PreflightResult,
)
from app.eligibility.models import Requirement
from app.errors import ApiError


class FakeStore:
    def __init__(self, identity, fake):
        requirements = (
            Requirement(
                id="python",
                rule_type="skill",
                threshold={"skill": "Python"},
            ),
        )
        self.claim = RunClaim(
            identity=identity,
            run_id=uuid4(),
            cv_document_id=uuid4(),
            consent_version="a" * 64,
            requirements_digest=requirements_digest(requirements),
        )
        self.input = RunInputs(
            identity=identity,
            cv_document_id=self.claim.cv_document_id,
            consent_version=self.claim.consent_version,
            cv_text="Skills: Python",
            requirements=requirements,
        )
        self.admission = self.claim
        self.adaptation_id = uuid4()
        self.dispatch_allowed = True
        self.complete_error = False
        self.abort_error = False
        self.cancel_dispatch = False
        self.fake = fake
        self.calls = []

    async def admit(self, identity, *, confirmed_cost):
        self.calls.append("admit")
        assert identity == self.claim.identity
        return self.admission

    async def inputs(self, claim):
        self.calls.append("inputs")
        return self.input

    async def authorize_dispatch(self, claim):
        self.calls.append("authorize")
        assert self.fake.calls == []

        if self.cancel_dispatch:
            raise CancelledError()

        return self.dispatch_allowed

    async def complete(self, claim, result):
        self.calls.append("complete")
        assert len(self.fake.calls) == 1
        assert result.draft.assessments[0].status == "met"

        if self.complete_error:
            raise RuntimeError("Synthetic uncertain completion")

        return self.adaptation_id

    async def abort(self, claim):
        self.calls.append("abort")

        if self.abort_error:
            raise RuntimeError("Synthetic reconciliation failure")


@pytest.fixture
def case():
    student = CurrentUser(id=uuid4(), role="student", verified=True)
    request = AdaptationRequest(opportunity_id=uuid4(), key=uuid4())
    identity = RequestIdentity(student.id, request.key, request.opportunity_id)

    fake = FakeLLM(
        [
            json.dumps(
                {
                    "assessments": [
                        {
                            "requirement_id": "python",
                            "status": "met",
                            "evidence_ids": ["ev-1"],
                        }
                    ],
                    "suggestions": [],
                }
            ),
        ]
    )
    store = FakeStore(identity, fake)
    generator = CvAdaptorService(LLMGateway(fake, max_retries=0))
    service = CvAdaptorExecution(store=store, generator=generator)

    return student, request, store, fake, service


async def test_execution_completes_after_authorized_generation(case):
    student, request, store, fake, service = case

    result = await service.run(student, request)

    assert result.outcome == ExecutionOutcome.COMPLETED
    assert result.adaptation_id == store.adaptation_id
    assert store.calls == ["admit", "inputs", "authorize", "complete"]
    assert len(fake.calls) == 1


async def test_unverified_student_cannot_admit(case):
    student, request, store, fake, service = case

    with pytest.raises(ApiError) as error:
        await service.run(replace(student, verified=False), request)

    assert error.value.status == 403
    assert store.calls == []
    assert fake.calls == []


@pytest.mark.parametrize(
    "outcome",
    [ExecutionOutcome.COMPLETED, ExecutionOutcome.IN_PROGRESS],
)
async def test_replays_do_not_read_inputs_or_generate(case, outcome):
    student, request, store, fake, service = case
    expected = ExecutionResult(
        outcome,
        adaptation_id=(store.adaptation_id if outcome == ExecutionOutcome.COMPLETED else None),
    )
    store.admission = AdmissionReply(store.claim.identity, expected)

    assert await service.run(student, request) == expected
    assert store.calls == ["admit"]
    assert fake.calls == []


async def test_unconfirmed_paid_run_never_generates(case):
    student, request, store, fake, service = case

    expected = ExecutionResult(
        ExecutionOutcome.NOT_ADMITTED,
        preflight=PreflightResult(
            PreflightOutcome.CONFIRMATION_REQUIRED,
            extra_run_cost=20,
        ),
    )
    store.admission = AdmissionReply(store.claim.identity, expected)

    assert await service.run(student, request) == expected
    assert store.calls == ["admit"]
    assert fake.calls == []


async def test_mismatched_claim_is_never_used_or_aborted(case):
    student, request, store, fake, service = case
    other_identity = replace(store.claim.identity, student_id=uuid4())
    store.admission = replace(store.claim, identity=other_identity)

    with pytest.raises(ApiError):
        await service.run(student, request)

    assert store.calls == ["admit"]
    assert fake.calls == []


@pytest.mark.parametrize("variant", ["missing", "replaced", "requirements"])
async def test_changed_inputs_abort_before_dispatch(case, variant):
    student, request, store, fake, service = case

    if variant == "missing":
        store.input = None
    elif variant == "replaced":
        store.input = replace(store.input, cv_document_id=uuid4())
    else:
        store.input = replace(store.input, requirements=())

    assert (await service.run(student, request)).outcome == ExecutionOutcome.CONTEXT_CHANGED

    assert store.calls == ["admit", "inputs", "abort"]
    assert fake.calls == []


async def test_dispatch_denial_aborts_without_provider_call(case):
    student, request, store, fake, service = case
    store.dispatch_allowed = False

    assert (await service.run(student, request)).outcome == ExecutionOutcome.CONTEXT_CHANGED

    assert store.calls == ["admit", "inputs", "authorize", "abort"]
    assert fake.calls == []


async def test_stale_completion_does_not_retry_or_double_abort(case):
    student, request, store, fake, service = case
    store.adaptation_id = None

    result = await service.run(student, request)

    assert result.outcome == ExecutionOutcome.CONTEXT_CHANGED
    assert store.calls == ["admit", "inputs", "authorize", "complete"]
    assert len(fake.calls) == 1


async def test_invalid_ai_output_aborts_and_returns_safe_error(case):
    student, request, store, fake, service = case
    fake.answers = ["invalid JSON"]

    with pytest.raises(ApiError) as error:
        await service.run(student, request)

    assert error.value.code == "adaptation_unavailable"
    assert store.calls == ["admit", "inputs", "authorize", "abort"]
    assert len(fake.calls) == 1


async def test_uncertain_completion_uses_authoritative_reconciliation(case):
    student, request, store, fake, service = case
    store.complete_error = True

    with pytest.raises(ApiError):
        await service.run(student, request)

    assert store.calls == ["admit", "inputs", "authorize", "complete", "abort"]
    assert len(fake.calls) == 1


async def test_failed_reconciliation_is_not_reported_as_complete(case):
    student, request, store, _, service = case
    store.dispatch_allowed = False
    store.abort_error = True

    with pytest.raises(ApiError) as error:
        await service.run(student, request)

    assert error.value.code == "adaptation_reconciliation_pending"


async def test_cancellation_is_preserved_and_reconciled(case):
    student, request, store, fake, service = case
    store.cancel_dispatch = True

    with pytest.raises(CancelledError):
        await service.run(student, request)

    assert store.calls == ["admit", "inputs", "authorize", "abort"]
    assert fake.calls == []
