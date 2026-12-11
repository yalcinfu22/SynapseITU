"""CV Adaptor service tests (WBS-4.1, FR-22, NFR-22, NFR-23)."""

import json

import pytest

from app.ai.errors import AIResponseError, AITimeoutError
from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.cv_adaptor.models import AdaptationDraft
from app.cv_adaptor.service import CvAdaptorService
from app.eligibility.models import Requirement


@pytest.fixture
def requirements():
    return [
        Requirement(
            id="req-python",
            rule_type="skill",
            threshold={"skill": "Python"},
            must_have=True,
            label="Synthetic private label",
        ),
        Requirement(
            id="req-docker",
            rule_type="skill",
            threshold={"skill": "Docker"},
            must_have=False,
        ),
    ]


@pytest.fixture
def cv_text():
    return (
        "Name: Synthetic Student\n"
        "Email: private@example.test\n"
        "Phone: +90 555 123 4567\n"
        "Skills: Python, Photoshop\n"
        "Learning: Docker"
    )


@pytest.fixture
def valid_response():
    return {
        "assessments": [
            {
                "requirement_id": "req-python",
                "status": "met",
                "evidence_ids": ["ev-1"],
            },
            {
                "requirement_id": "req-docker",
                "status": "partly_met",
                "evidence_ids": ["ev-3"],
            },
        ],
        "suggestions": [
            {
                "kind": "highlight",
                "evidence_ids": ["ev-1"],
            },
        ],
    }


def make_service(response):
    fake = FakeLLM([json.dumps(response)])

    gateway = LLMGateway(
        fake,
        max_retries=0,
    )

    return CvAdaptorService(gateway), fake


async def test_generate_validated_adaptation(
    cv_text,
    requirements,
    valid_response,
):
    service, fake = make_service(valid_response)

    result = await service.generate(
        cv_text,
        requirements,
    )

    assert result.draft == AdaptationDraft.model_validate(
        valid_response,
    )

    assert result.evidence.excerpts == {
        "ev-1": "Skills: Python",
        "ev-3": "Learning: Docker",
    }

    assert len(fake.calls) == 1

    assert fake.calls[0]["schema"] is AdaptationDraft


async def test_prompt_contains_only_relevant_cv_evidence(
    cv_text,
    requirements,
    valid_response,
):
    service, fake = make_service(valid_response)

    await service.generate(
        cv_text,
        requirements,
    )

    messages = fake.calls[0]["messages"]
    outbound = json.dumps(messages)

    assert "Python" in outbound
    assert "Docker" in outbound

    assert "Photoshop" not in outbound
    assert "Synthetic Student" not in outbound
    assert "private@example.test" not in outbound
    assert "555 123 4567" not in outbound
    assert "Synthetic private label" not in outbound

    payload = json.loads(messages[-1]["content"])

    assert payload["excerpts"] == {
        "ev-1": "Skills: Python",
        "ev-3": "Learning: Docker",
    }

    assert len(payload["requirements"]) == 2


async def test_missing_evidence_does_not_create_qualifications(
    requirements,
    valid_response,
):
    for assessment in valid_response["assessments"]:
        assessment["status"] = "missing"
        assessment["evidence_ids"] = []

    valid_response["suggestions"] = []

    service, fake = make_service(valid_response)

    result = await service.generate(
        "Skills: Photoshop",
        requirements,
    )

    assert all(assessment.status == "missing" for assessment in result.draft.assessments)

    assert result.draft.suggestions == []
    assert result.evidence.excerpts == {}
    assert len(fake.calls) == 1


async def test_unsupported_suggestions_are_filtered(
    cv_text,
    requirements,
    valid_response,
):
    valid_response["suggestions"].extend(
        [
            {
                "kind": "highlight",
                "evidence_ids": ["ev-unknown"],
            },
            {
                "kind": "reword",
                "evidence_ids": ["ev-1"],
            },
        ]
    )

    service, _ = make_service(valid_response)

    result = await service.generate(
        cv_text,
        requirements,
    )

    assert len(result.draft.suggestions) == 1

    assert result.draft.suggestions[0].kind == "highlight"

    assert result.draft.suggestions[0].evidence_ids == [
        "ev-1",
    ]


async def test_unsupported_assessment_fails_adaptation(
    cv_text,
    requirements,
    valid_response,
):
    valid_response["assessments"][1]["status"] = "met"

    service, fake = make_service(valid_response)

    with pytest.raises(ValueError):
        await service.generate(
            cv_text,
            requirements,
        )

    assert len(fake.calls) == 1


async def test_invalid_schema_fails_without_retry(
    cv_text,
    requirements,
):
    fake = FakeLLM(["{}"])

    gateway = LLMGateway(
        fake,
        max_retries=0,
    )

    service = CvAdaptorService(gateway)

    with pytest.raises(AIResponseError):
        await service.generate(
            cv_text,
            requirements,
        )

    assert len(fake.calls) == 1


async def test_llm_timeout_is_propagated(
    cv_text,
    requirements,
    valid_response,
):
    fake = FakeLLM(
        [json.dumps(valid_response)],
        delay_s=0.2,
    )

    gateway = LLMGateway(
        fake,
        timeout_s=0.01,
        max_retries=0,
    )

    service = CvAdaptorService(gateway)

    with pytest.raises(AITimeoutError):
        await service.generate(
            cv_text,
            requirements,
        )

    assert len(fake.calls) == 1


async def test_empty_requirements_prevent_ai_dispatch(
    cv_text,
    valid_response,
):
    service, fake = make_service(valid_response)

    with pytest.raises(ValueError):
        await service.generate(
            cv_text,
            [],
        )

    assert fake.calls == []


async def test_duplicate_requirements_prevent_ai_dispatch(
    cv_text,
    requirements,
    valid_response,
):
    service, fake = make_service(valid_response)

    with pytest.raises(ValueError):
        await service.generate(
            cv_text,
            [
                requirements[0],
                requirements[0],
            ],
        )

    assert fake.calls == []


def test_retry_enabled_gateway_is_rejected():
    fake = FakeLLM([])

    gateway = LLMGateway(
        fake,
        max_retries=2,
    )

    with pytest.raises(ValueError):
        CvAdaptorService(gateway)

    assert fake.calls == []
