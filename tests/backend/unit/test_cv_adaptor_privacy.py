"""CV Adaptor privacy boundary regressions (NFR-07, NFR-23)."""

import json

import pytest

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.cv_adaptor.security import validate_prompt_privacy
from app.cv_adaptor.service import CvAdaptorService
from app.eligibility.models import Requirement


def make_service(answers=None):
    fake = FakeLLM(
        answers if answers is not None else [],
    )

    service = CvAdaptorService(
        LLMGateway(
            fake,
            max_retries=0,
        )
    )

    return service, fake


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(
            {"skill": "private＠example．test"},
            id="fullwidth-email",
        ),
        pytest.param(
            {"skill": "private\u200b@example.test"},
            id="zero-width-email",
        ),
        pytest.param(
            {"skill": "＋９０ ５５５ １２３ ４５６７"},
            id="fullwidth-phone",
        ),
        pytest.param(
            {"fields": ["private@", "example.test"]},
            id="split-email",
        ),
        pytest.param(
            {"fields": ["+90 555", "123 4567"]},
            id="split-phone",
        ),
        pytest.param(
            {"private＠example．test": "Python"},
            id="normalized-sensitive-key",
        ),
    ],
)
def test_normalized_contact_data_is_rejected(payload):
    prompt = json.dumps(
        payload,
        ensure_ascii=False,
    )

    with pytest.raises(
        ValueError,
        match="Potential personal data",
    ):
        validate_prompt_privacy(prompt)


@pytest.mark.parametrize(
    ("rule_type", "threshold"),
    [
        pytest.param(
            "skill",
            {"skill": ["Python"]},
            id="skill-must-be-string",
        ),
        pytest.param(
            "skill",
            {"skill": {"name": "PRIVATE_MARKER"}},
            id="nested-skill-object",
        ),
        pytest.param(
            "field_of_study",
            {"fields": [{"name": "PRIVATE_MARKER"}]},
            id="nested-field-object",
        ),
        pytest.param(
            "field_of_study",
            {"fields": "Computer Engineering"},
            id="fields-must-be-list",
        ),
        pytest.param(
            "field_of_study",
            {"fields": []},
            id="empty-field-list",
        ),
        pytest.param(
            "degree_level",
            {"min": "PRIVATE_MARKER"},
            id="unknown-degree-level",
        ),
        pytest.param(
            "language",
            {"code": "PRIVATE_MARKER", "min": "B2"},
            id="invalid-language-code",
        ),
        pytest.param(
            "language",
            {"code": "en", "min": "PRIVATE_MARKER"},
            id="invalid-language-level",
        ),
        pytest.param(
            "grade",
            {"min": True, "scale": 4.0},
            id="boolean-grade",
        ),
        pytest.param(
            "grade",
            {"min": "3.0", "scale": 4.0},
            id="string-grade",
        ),
        pytest.param(
            "grade",
            {"min": 5.0, "scale": 4.0},
            id="grade-exceeds-scale",
        ),
        pytest.param(
            "skill",
            {
                "skill": "Python",
                "extra": "PRIVATE_MARKER",
            },
            id="unexpected-threshold-field",
        ),
        pytest.param(
            "skill",
            {},
            id="missing-required-threshold",
        ),
        pytest.param(
            "skill",
            {"skill": "   "},
            id="empty-normalized-skill",
        ),
    ],
)
async def test_invalid_requirement_never_reaches_provider(
    rule_type,
    threshold,
):
    requirements = [
        Requirement(
            id="req-primary",
            rule_type=rule_type,
            threshold=threshold,
        )
    ]

    service, fake = make_service()

    with pytest.raises(
        ValueError,
        match="Invalid CV Adaptor requirement",
    ) as error:
        await service.generate(
            "Skills: Python",
            requirements,
        )

    assert fake.calls == []

    assert "PRIVATE_MARKER" not in str(error.value)


@pytest.mark.parametrize(
    ("cv_text", "rule_type", "threshold"),
    [
        pytest.param(
            "Skills: private＠example．test",
            "skill",
            {"skill": "private＠example．test"},
            id="normalized-email-in-evidence",
        ),
        pytest.param(
            "Skills: Python",
            "field_of_study",
            {"fields": ["private@", "example.test"]},
            id="split-email-in-threshold",
        ),
        pytest.param(
            "Skills: Python",
            "field_of_study",
            {"fields": ["+90 555", "123 4567"]},
            id="split-phone-in-threshold",
        ),
    ],
)
async def test_sensitive_payload_prevents_provider_dispatch(
    cv_text,
    rule_type,
    threshold,
):
    requirements = [
        Requirement(
            id="req-primary",
            rule_type=rule_type,
            threshold=threshold,
        )
    ]

    service, fake = make_service()

    with pytest.raises(
        ValueError,
        match="Potential personal data",
    ):
        await service.generate(
            cv_text,
            requirements,
        )

    assert fake.calls == []


async def test_actual_outbound_payload_excludes_unrelated_private_data():
    cv_text = (
        "Name: PRIVATE_PERSON_MARKER\n"
        "Email: private＠example．test\n"
        "Phone: +90 555 123 4567\n"
        "Address: PRIVATE_ADDRESS_MARKER\n"
        "Website: https://private.example.test\n"
        "\n"
        "Skills: Python, Photoshop"
    )

    requirements = [
        Requirement(
            id="req-python",
            rule_type="skill",
            threshold={"skill": "Python"},
            label="PRIVATE_REQUIREMENT_LABEL",
        )
    ]

    response = {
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

    service, fake = make_service(
        [json.dumps(response)],
    )

    result = await service.generate(
        cv_text,
        requirements,
    )

    assert result.draft.assessments[0].status == "met"
    assert len(fake.calls) == 1

    messages = fake.calls[0]["messages"]

    outbound = json.dumps(
        messages,
        ensure_ascii=False,
    )

    for private_value in (
        "PRIVATE_PERSON_MARKER",
        "PRIVATE_ADDRESS_MARKER",
        "PRIVATE_REQUIREMENT_LABEL",
        "private＠example．test",
        "private@example.test",
        "555 123 4567",
        "private.example.test",
        "Photoshop",
    ):
        assert private_value not in outbound

    payload = json.loads(messages[-1]["content"])

    assert payload["excerpts"] == {
        "ev-1": "Skills: Python",
    }

    assert payload["requirements"] == [
        {
            "requirement_id": "req-python",
            "rule_type": "skill",
            "must_have": True,
            "threshold": {"skill": "Python"},
        }
    ]


@pytest.mark.parametrize(
    ("requirement_id", "threshold", "message"),
    [
        pytest.param(
            "req-primary",
            {"skill": {"name": "PRIVATE_MARKER"}},
            "Invalid CV Adaptor requirement",
            id="invalid-threshold-before-matching",
        ),
        pytest.param(
            "private＠example．test",
            {"skill": "Python"},
            "Potential personal data",
            id="private-identifier-before-matching",
        ),
    ],
)
def test_requirement_preflight_precedes_eligibility(
    monkeypatch,
    requirement_id,
    threshold,
    message,
):
    from app.cv_adaptor import evidence

    def unexpected_check(*args, **kwargs):
        pytest.fail("Invalid requirement reached eligibility matching.")

    monkeypatch.setattr(
        evidence,
        "check",
        unexpected_check,
    )

    requirements = [
        Requirement(
            id=requirement_id,
            rule_type="skill",
            threshold=threshold,
        )
    ]

    with pytest.raises(
        ValueError,
        match=message,
    ):
        evidence.build_evidence(
            "Skills: Python",
            requirements,
        )


def test_contact_fragments_across_nested_values():
    payload = {
        "left": ["private@"],
        "right": {
            "domain": "example.test",
        },
    }

    with pytest.raises(
        ValueError,
        match="Potential personal data",
    ):
        validate_prompt_privacy(
            json.dumps(
                payload,
                ensure_ascii=False,
            )
        )
