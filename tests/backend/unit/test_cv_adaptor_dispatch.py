"""CV Adaptor dispatch admission boundary regressions."""

import json
from asyncio import CancelledError

import pytest

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.cv_adaptor.service import CvAdaptorService
from app.eligibility.models import Requirement


@pytest.fixture
def case():
    requirements = [
        Requirement(
            id="python",
            rule_type="skill",
            threshold={"skill": "Python"},
        )
    ]
    response = {
        "assessments": [
            {
                "requirement_id": "python",
                "status": "met",
                "evidence_ids": ["ev-1"],
            }
        ],
        "suggestions": [],
    }
    fake = FakeLLM([json.dumps(response)])
    gateway = LLMGateway(fake, max_retries=0)

    return CvAdaptorService(gateway), gateway, fake, requirements


async def test_authorization_precedes_single_provider_dispatch(case):
    service, _, fake, requirements = case
    calls = []

    async def authorize():
        assert fake.calls == []
        calls.append("authorized")

    result = await service.generate(
        "Skills: Python",
        requirements,
        before_dispatch=authorize,
    )

    assert calls == ["authorized"]
    assert len(fake.calls) == 1
    assert result.draft.assessments[0].status == "met"


async def test_denied_dispatch_never_reaches_provider(case):
    service, _, fake, requirements = case

    async def authorize():
        raise PermissionError("Synthetic dispatch denial")

    with pytest.raises(PermissionError):
        await service.generate(
            "Skills: Python",
            requirements,
            before_dispatch=authorize,
        )

    assert fake.calls == []


async def test_cancellation_before_dispatch_is_preserved(case):
    service, _, fake, requirements = case

    async def authorize():
        raise CancelledError()

    with pytest.raises(CancelledError):
        await service.generate(
            "Skills: Python",
            requirements,
            before_dispatch=authorize,
        )

    assert fake.calls == []


async def test_invalid_input_does_not_admit_dispatch(case):
    service, _, fake, _ = case
    calls = []

    async def authorize():
        calls.append("authorized")

    with pytest.raises(ValueError):
        await service.generate(
            "Skills: Python",
            [],
            before_dispatch=authorize,
        )

    assert calls == []
    assert fake.calls == []


async def test_changed_retry_policy_after_authorization_is_rejected(case):
    service, gateway, fake, requirements = case

    async def authorize():
        gateway.max_retries = 1

    with pytest.raises(ValueError, match="retries disabled"):
        await service.generate(
            "Skills: Python",
            requirements,
            before_dispatch=authorize,
        )

    assert fake.calls == []
