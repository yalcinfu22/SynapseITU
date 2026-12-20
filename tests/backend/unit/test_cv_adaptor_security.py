"""CV Adaptor security regression tests (NFR-07, NFR-23)."""

import json

import pytest

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.cv_adaptor.evidence import build_evidence
from app.cv_adaptor.models import AdaptationDraft
from app.cv_adaptor.preview import build_adaptation_preview
from app.cv_adaptor.service import AdaptationResult, CvAdaptorService
from app.eligibility.models import Requirement


def language_requirement(
    minimum="B2",
    must_have=True,
    weight=1.0,
    label="English proficiency",
):
    return Requirement(
        id="req-english",
        rule_type="language",
        threshold={
            "code": "en",
            "min": minimum,
        },
        must_have=must_have,
        weight=weight,
        label=label,
    )


@pytest.fixture
def original_adaptation():
    cv_text = "Language: en C1"

    requirements = [
        language_requirement(),
    ]

    evidence = build_evidence(
        cv_text,
        requirements,
    )

    draft = AdaptationDraft.model_validate(
        {
            "assessments": [
                {
                    "requirement_id": "req-english",
                    "status": "met",
                    "evidence_ids": ["ev-1"],
                }
            ],
            "suggestions": [
                {
                    "kind": "highlight",
                    "evidence_ids": ["ev-1"],
                }
            ],
        }
    )

    result = AdaptationResult(
        draft=draft,
        evidence=evidence,
    )

    return cv_text, requirements, result


@pytest.mark.parametrize(
    "changes",
    [
        {"minimum": "B1"},
        {"must_have": False},
        {"weight": 2.0},
        {"label": "Updated English requirement"},
    ],
)
def test_changed_requirements_invalidate_adaptation(
    original_adaptation,
    changes,
):
    cv_text, _, result = original_adaptation

    changed_requirements = [
        language_requirement(**changes),
    ]

    new_evidence = build_evidence(
        cv_text,
        changed_requirements,
    )

    # The change must not be hidden by identical
    # evidence and assessment results.
    assert new_evidence.requirement_support == result.evidence.requirement_support

    assert new_evidence.source_digest == result.evidence.source_digest

    with pytest.raises(
        ValueError,
        match="requirements have changed",
    ):
        build_adaptation_preview(
            cv_text,
            changed_requirements,
            result,
            accepted_indices={0},
        )


def test_equivalent_requirement_objects_remain_valid(
    original_adaptation,
):
    cv_text, _, result = original_adaptation

    equivalent_requirements = [
        language_requirement(),
    ]

    segments = build_adaptation_preview(
        cv_text,
        equivalent_requirements,
        result,
        accepted_indices={0},
    )

    assert "".join(segment.text for segment in segments) == cv_text

    assert [segment.text for segment in segments if segment.highlighted] == ["Language: en C1"]


@pytest.mark.parametrize(
    (
        "cv_text",
        "requirement_id",
        "rule_type",
        "threshold",
        "sensitive_value",
    ),
    [
        (
            "Skills: private@example.test",
            "req-skill",
            "skill",
            {"skill": "private@example.test"},
            "private@example.test",
        ),
        (
            "Skills: Python",
            "private@example.test",
            "skill",
            {"skill": "Python"},
            "private@example.test",
        ),
        (
            "Field: private@example.test",
            "req-field",
            "field_of_study",
            {"fields": ["private@example.test"]},
            "private@example.test",
        ),
        (
            "Skills: +90 555 123 4567",
            "req-skill",
            "skill",
            {"skill": "+90 555 123 4567"},
            "+90 555 123 4567",
        ),
    ],
)
async def test_sensitive_prompt_data_prevents_dispatch(
    cv_text,
    requirement_id,
    rule_type,
    threshold,
    sensitive_value,
):
    requirements = [
        Requirement(
            id=requirement_id,
            rule_type=rule_type,
            threshold=threshold,
        ),
    ]

    fake = FakeLLM(
        [
            json.dumps(
                {
                    "assessments": [
                        {
                            "requirement_id": requirement_id,
                            "status": "met",
                            "evidence_ids": ["ev-1"],
                        }
                    ],
                    "suggestions": [],
                }
            )
        ]
    )

    service = CvAdaptorService(
        LLMGateway(
            fake,
            max_retries=0,
        )
    )

    with pytest.raises(
        ValueError,
        match="Potential personal data",
    ) as error:
        await service.generate(
            cv_text,
            requirements,
        )

    # Rejected input must never reach the AI provider.
    assert fake.calls == []

    # Exception messages must not repeat private values.
    assert sensitive_value not in str(error.value)


async def test_unrelated_contact_information_remains_excluded():
    cv_text = (
        "Name: Synthetic Student\n"
        "Email: private@example.test\n"
        "Phone: +90 555 123 4567\n"
        "Skills: Python"
    )

    requirements = [
        Requirement(
            id="req-python",
            rule_type="skill",
            threshold={"skill": "Python"},
        ),
    ]

    fake = FakeLLM(
        [
            json.dumps(
                {
                    "assessments": [
                        {
                            "requirement_id": "req-python",
                            "status": "met",
                            "evidence_ids": ["ev-1"],
                        }
                    ],
                    "suggestions": [
                        {
                            "kind": "highlight",
                            "evidence_ids": ["ev-1"],
                        }
                    ],
                }
            )
        ]
    )

    service = CvAdaptorService(
        LLMGateway(
            fake,
            max_retries=0,
        )
    )

    result = await service.generate(
        cv_text,
        requirements,
    )

    assert result.draft.assessments[0].status == "met"

    assert len(fake.calls) == 1

    prompt = fake.calls[0]["messages"][-1]["content"]

    assert "Skills: Python" in prompt
    assert "Synthetic Student" not in prompt
    assert "private@example.test" not in prompt
    assert "+90 555 123 4567" not in prompt
