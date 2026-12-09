"""Ten synthetic CV-opportunity pairs (WBS-4.1, NFR-23).

Expected assessments are independently specified fixtures.
FakeLLM exercises the gateway and grounding pipeline without
sending real CV data to an external provider.
"""

import json

import pytest

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.cv_adaptor.preview import build_highlight_preview
from app.cv_adaptor.service import CvAdaptorService
from app.eligibility.models import Requirement


@pytest.mark.parametrize(
    (
        "cv_line",
        "rule_type",
        "threshold",
        "expected_status",
    ),
    [
        pytest.param(
            "Skills: Python",
            "skill",
            {"skill": "Python"},
            "met",
            id="01-explicit-skill",
        ),
        pytest.param(
            "Learning: Docker",
            "skill",
            {"skill": "Docker"},
            "partly_met",
            id="02-learning-context",
        ),
        pytest.param(
            "Skills: JavaScript",
            "skill",
            {"skill": "Java"},
            "missing",
            id="03-substring-confusion",
        ),
        pytest.param(
            "No experience with Python.",
            "skill",
            {"skill": "Python"},
            "missing",
            id="04-negated-skill",
        ),
        pytest.param(
            "Degree: bachelor_student",
            "degree_level",
            {"min": "bachelor"},
            "partly_met",
            id="05-incomplete-degree",
        ),
        pytest.param(
            "Degree: master",
            "degree_level",
            {"min": "bachelor"},
            "met",
            id="06-higher-degree",
        ),
        pytest.param(
            "Field: Computer Engineering",
            "field_of_study",
            {"fields": ["Computer Engineering"]},
            "met",
            id="07-matching-field",
        ),
        pytest.param(
            "Language: en B1",
            "language",
            {"code": "en", "min": "B2"},
            "partly_met",
            id="08-partial-language",
        ),
        pytest.param(
            "Grade: 3.4/4.0",
            "grade",
            {"min": 3.0, "scale": 4.0},
            "met",
            id="09-matching-grade",
        ),
        pytest.param(
            "Grade: 85/100",
            "grade",
            {"min": 3.0, "scale": 4.0},
            "missing",
            id="10-incompatible-grade-scale",
        ),
    ],
)
async def test_synthetic_cv_opportunity_pair(
    cv_line,
    rule_type,
    threshold,
    expected_status,
):
    cv_text = f"Name: Synthetic Student\nEmail: private@example.test\n{cv_line}\n"

    requirements = [
        Requirement(
            id="req-primary",
            rule_type=rule_type,
            threshold=threshold,
            must_have=True,
        ),
        Requirement(
            id="req-extra",
            rule_type="skill",
            threshold={"skill": "Rust"},
            must_have=False,
        ),
    ]

    has_evidence = expected_status != "missing"

    expected_assessments = [
        {
            "requirement_id": "req-primary",
            "status": expected_status,
            "evidence_ids": (["ev-1"] if has_evidence else []),
        },
        {
            "requirement_id": "req-extra",
            "status": "missing",
            "evidence_ids": [],
        },
    ]

    expected_suggestions = (
        [
            {
                "kind": "highlight",
                "evidence_ids": ["ev-1"],
            },
        ]
        if has_evidence
        else []
    )

    # Inject an unsupported proposal into every response.
    proposed_suggestions = [
        *expected_suggestions,
        {
            "kind": "highlight",
            "evidence_ids": ["ev-fabricated"],
        },
    ]

    if has_evidence:
        proposed_suggestions.append(
            {
                "kind": "reword",
                "evidence_ids": ["ev-fabricated"],
            }
        )

    fake = FakeLLM(
        [
            json.dumps(
                {
                    "assessments": expected_assessments,
                    "suggestions": proposed_suggestions,
                }
            ),
        ],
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

    # Every requirement must receive the expected assessment.
    assert [
        assessment.model_dump() for assessment in result.draft.assessments
    ] == expected_assessments

    # Unsupported proposals must never reach the student.
    assert [
        suggestion.model_dump() for suggestion in result.draft.suggestions
    ] == expected_suggestions

    if has_evidence:
        assert result.evidence.excerpts == {
            "ev-1": cv_line,
        }
    else:
        assert result.evidence.excerpts == {}

    # Verify the outbound payload against synthetic markers.
    assert len(fake.calls) == 1

    outbound = json.dumps(
        fake.calls[0]["messages"],
    )

    assert "Synthetic Student" not in outbound
    assert "private@example.test" not in outbound

    # Rejecting every suggestion preserves all source text.
    rejected_preview = build_highlight_preview(
        cv_text,
        requirements,
        result,
        accepted_indices=set(),
    )

    assert "".join(segment.text for segment in rejected_preview) == cv_text

    assert not any(segment.highlighted for segment in rejected_preview)

    # Accepting supported suggestions changes presentation
    # only, without adding or removing qualifications.
    accepted_preview = build_highlight_preview(
        cv_text,
        requirements,
        result,
        accepted_indices=({0} if has_evidence else set()),
    )

    assert "".join(segment.text for segment in accepted_preview) == cv_text

    highlighted = [segment.text for segment in accepted_preview if segment.highlighted]

    assert highlighted == ([cv_line] if has_evidence else [])
