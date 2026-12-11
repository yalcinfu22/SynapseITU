"""Meaning-preserving CV rewording tests (FR-22, FR-23, NFR-23)."""

import json

import pytest

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.cv_adaptor.evidence import build_evidence
from app.cv_adaptor.preview import build_adaptation_preview
from app.cv_adaptor.service import CvAdaptorService
from app.eligibility.models import Requirement


def requirement(rule_type, threshold, requirement_id="req-1"):
    return Requirement(
        id=requirement_id,
        rule_type=rule_type,
        threshold=threshold,
    )


@pytest.mark.parametrize(
    (
        "cv_text",
        "rule_type",
        "threshold",
        "expected_status",
        "expected_rewording",
    ),
    [
        (
            "Degree: bachelor_student",
            "degree_level",
            {"min": "bachelor"},
            "partly_met",
            "Degree: Bachelor's degree (in progress)",
        ),
        (
            "Degree: bachelor",
            "degree_level",
            {"min": "bachelor"},
            "met",
            "Degree: Bachelor's degree",
        ),
        (
            "Degree: master",
            "degree_level",
            {"min": "bachelor"},
            "met",
            "Degree: Master's degree",
        ),
        (
            "Language: en B1",
            "language",
            {"code": "en", "min": "B2"},
            "partly_met",
            "Language: English (CEFR B1)",
        ),
        (
            "Language: en B2",
            "language",
            {"code": "en", "min": "B2"},
            "met",
            "Language: English (CEFR B2)",
        ),
        (
            "Language: tr C1",
            "language",
            {"code": "tr", "min": "B2"},
            "met",
            "Language: Turkish (CEFR C1)",
        ),
    ],
)
def test_supported_rewording_preserves_qualification(
    cv_text,
    rule_type,
    threshold,
    expected_status,
    expected_rewording,
):
    evidence = build_evidence(
        cv_text,
        [requirement(rule_type, threshold)],
    )

    assert evidence.requirement_support == {
        "req-1": {
            "ev-1": expected_status,
        },
    }

    assert evidence.rewordings == {
        "ev-1": expected_rewording,
    }

    assert "reword" in (evidence.suggestion_permissions["ev-1"])


@pytest.mark.parametrize(
    ("cv_text", "rule_type", "threshold"),
    [
        (
            "Skills: Python",
            "skill",
            {"skill": "Python"},
        ),
        (
            "Language: zz B2",
            "language",
            {"code": "zz", "min": "B2"},
        ),
        (
            "Degree: unknown",
            "degree_level",
            {"min": "bachelor"},
        ),
        (
            "Learning: Docker",
            "skill",
            {"skill": "Docker"},
        ),
    ],
)
def test_unregistered_rewording_is_not_authorized(
    cv_text,
    rule_type,
    threshold,
):
    evidence = build_evidence(
        cv_text,
        [requirement(rule_type, threshold)],
    )

    assert evidence.rewordings == {}

    assert all(
        "reword" not in permissions for permissions in evidence.suggestion_permissions.values()
    )


async def generate_result(
    cv_text,
    requirements,
    assessments,
    suggestions,
):
    fake = FakeLLM(
        [
            json.dumps(
                {
                    "assessments": assessments,
                    "suggestions": suggestions,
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

    return result, fake


@pytest.fixture
async def adaptation():
    cv_text = "Name: Synthetic Student\r\nLanguage: en B1\r\n"

    requirements = [
        requirement(
            "language",
            {"code": "en", "min": "B2"},
        ),
    ]

    result, fake = await generate_result(
        cv_text,
        requirements,
        [
            {
                "requirement_id": "req-1",
                "status": "partly_met",
                "evidence_ids": ["ev-1"],
            },
        ],
        [
            {
                "kind": "reword",
                "evidence_ids": ["ev-1"],
            },
            {
                "kind": "highlight",
                "evidence_ids": ["ev-1"],
            },
        ],
    )

    return cv_text, requirements, result, fake


def test_gateway_preserves_authorized_rewording(
    adaptation,
):
    _, _, result, fake = adaptation

    assert [suggestion.kind for suggestion in result.draft.suggestions] == [
        "reword",
        "highlight",
    ]

    assert len(fake.calls) == 1

    payload = json.loads(
        fake.calls[0]["messages"][-1]["content"],
    )

    assert payload["rewordings"] == {
        "ev-1": "Language: English (CEFR B1)",
    }

    assert "Synthetic Student" not in json.dumps(payload)


def test_rejecting_rewording_preserves_original(
    adaptation,
):
    cv_text, requirements, result, _ = adaptation

    segments = build_adaptation_preview(
        cv_text,
        requirements,
        result,
        accepted_indices=set(),
    )

    assert "".join(segment.text for segment in segments) == cv_text

    assert not any(segment.highlighted for segment in segments)


def test_accepting_rewording_preserves_language_level(
    adaptation,
):
    cv_text, requirements, result, _ = adaptation

    segments = build_adaptation_preview(
        cv_text,
        requirements,
        result,
        accepted_indices={0},
    )

    assert "".join(segment.text for segment in segments) == (
        "Name: Synthetic Student\r\nLanguage: English (CEFR B1)\r\n"
    )

    assert not any(segment.highlighted for segment in segments)

    assert result.draft.assessments[0].status == "partly_met"


def test_accepting_highlight_does_not_apply_rewording(
    adaptation,
):
    cv_text, requirements, result, _ = adaptation

    segments = build_adaptation_preview(
        cv_text,
        requirements,
        result,
        accepted_indices={1},
    )

    assert "".join(segment.text for segment in segments) == cv_text

    assert [segment.text for segment in segments if segment.highlighted] == ["Language: en B1"]


def test_rewording_and_highlight_can_be_combined(
    adaptation,
):
    cv_text, requirements, result, _ = adaptation

    segments = build_adaptation_preview(
        cv_text,
        requirements,
        result,
        accepted_indices={0, 1},
    )

    assert "".join(segment.text for segment in segments) == (
        "Name: Synthetic Student\r\nLanguage: English (CEFR B1)\r\n"
    )

    assert (
        "".join(segment.text for segment in segments if segment.highlighted)
        == "Language: English (CEFR B1)"
    )


def test_tampered_rewording_is_rejected(
    adaptation,
):
    cv_text, requirements, result, _ = adaptation

    result.evidence.rewordings["ev-1"] = "Language: English (CEFR C2)"

    with pytest.raises(ValueError):
        build_adaptation_preview(
            cv_text,
            requirements,
            result,
            accepted_indices={0},
        )


async def test_all_four_operations_can_be_combined():
    cv_text = "Education\nDegree: bachelor\n\nSkills\nSkills: SQL\n\nLanguages\nLanguage: en B1"

    requirements = [
        requirement(
            "skill",
            {"skill": "Structured Query Language"},
            "req-sql",
        ),
        requirement(
            "language",
            {"code": "en", "min": "B2"},
            "req-english",
        ),
    ]

    result, _ = await generate_result(
        cv_text,
        requirements,
        [
            {
                "requirement_id": "req-sql",
                "status": "met",
                "evidence_ids": ["ev-2"],
            },
            {
                "requirement_id": "req-english",
                "status": "partly_met",
                "evidence_ids": ["ev-3"],
            },
        ],
        [
            {
                "kind": "reorder_section",
                "evidence_ids": ["ev-3"],
            },
            {
                "kind": "add_keyword",
                "evidence_ids": ["ev-2"],
            },
            {
                "kind": "reword",
                "evidence_ids": ["ev-3"],
            },
            {
                "kind": "highlight",
                "evidence_ids": ["ev-3"],
            },
        ],
    )

    assert len(result.draft.suggestions) == 4

    segments = build_adaptation_preview(
        cv_text,
        requirements,
        result,
        accepted_indices={0, 1, 2, 3},
    )

    assert "".join(segment.text for segment in segments) == (
        "Languages\n"
        "Language: English (CEFR B1)\n"
        "\n"
        "Education\n"
        "Degree: bachelor\n"
        "\n"
        "Skills\n"
        "Skills: SQL (Structured Query Language)"
    )

    assert (
        "".join(segment.text for segment in segments if segment.highlighted)
        == "Language: English (CEFR B1)"
    )


async def test_multi_evidence_rewording_is_discarded():
    cv_text = "Language: en B2\nLanguage: tr C1"

    requirements = [
        requirement(
            "language",
            {"code": "en", "min": "B2"},
            "req-english",
        ),
        requirement(
            "language",
            {"code": "tr", "min": "B2"},
            "req-turkish",
        ),
    ]

    result, _ = await generate_result(
        cv_text,
        requirements,
        [
            {
                "requirement_id": "req-english",
                "status": "met",
                "evidence_ids": ["ev-1"],
            },
            {
                "requirement_id": "req-turkish",
                "status": "met",
                "evidence_ids": ["ev-2"],
            },
        ],
        [
            {
                "kind": "reword",
                "evidence_ids": ["ev-1", "ev-2"],
            },
        ],
    )

    assert result.draft.suggestions == []


async def test_multiple_rewordings_preserve_source_boundaries():
    cv_text = (
        "Name: Synthetic Student\r\n"
        "  Degree: bachelor_student  \r\n"
        "Language: en B1\r\n"
        "Language: tr C1"
    )

    requirements = [
        requirement(
            "degree_level",
            {"min": "bachelor"},
            "req-degree",
        ),
        requirement(
            "language",
            {"code": "en", "min": "B2"},
            "req-english",
        ),
        requirement(
            "language",
            {"code": "tr", "min": "B2"},
            "req-turkish",
        ),
    ]

    result, _ = await generate_result(
        cv_text,
        requirements,
        [
            {
                "requirement_id": "req-degree",
                "status": "partly_met",
                "evidence_ids": ["ev-1"],
            },
            {
                "requirement_id": "req-english",
                "status": "partly_met",
                "evidence_ids": ["ev-2"],
            },
            {
                "requirement_id": "req-turkish",
                "status": "met",
                "evidence_ids": ["ev-3"],
            },
        ],
        [
            {
                "kind": "reword",
                "evidence_ids": ["ev-1"],
            },
            {
                "kind": "reword",
                "evidence_ids": ["ev-2"],
            },
            {
                "kind": "reword",
                "evidence_ids": ["ev-3"],
            },
        ],
    )

    assert len(result.draft.suggestions) == 3

    segments = build_adaptation_preview(
        cv_text,
        requirements,
        result,
        accepted_indices={0, 2},
    )

    assert "".join(segment.text for segment in segments) == (
        "Name: Synthetic Student\r\n"
        "  Degree: Bachelor's degree (in progress)  \r\n"
        "Language: en B1\r\n"
        "Language: Turkish (CEFR C1)"
    )

    assert not any(segment.highlighted for segment in segments)
