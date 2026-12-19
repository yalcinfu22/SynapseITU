"""Evidence-backed keyword addition tests (FR-22, FR-23, NFR-23)."""

import json

import pytest

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.cv_adaptor.evidence import build_evidence
from app.cv_adaptor.preview import build_adaptation_preview
from app.cv_adaptor.service import CvAdaptorService
from app.eligibility.models import Requirement


def requirement(skill):
    return Requirement(
        id="req-skill",
        rule_type="skill",
        threshold={"skill": skill},
    )


@pytest.mark.parametrize(
    ("abbreviation", "keyword"),
    [
        ("SQL", "Structured Query Language"),
        ("HTML", "Hypertext Markup Language"),
        ("CSS", "Cascading Style Sheets"),
    ],
)
def test_known_equivalent_keyword_is_supported(
    abbreviation,
    keyword,
):
    evidence = build_evidence(
        f"Skills: {abbreviation}",
        [requirement(keyword)],
    )

    assert evidence.requirement_support == {
        "req-skill": {
            "ev-1": "met",
        },
    }

    assert evidence.keyword_additions == {
        "ev-1": keyword,
    }

    assert "add_keyword" in (evidence.suggestion_permissions["ev-1"])


def test_reverse_terminology_equivalence():
    evidence = build_evidence(
        "Skills: Structured Query Language",
        [requirement("SQL")],
    )

    assert evidence.requirement_support == {
        "req-skill": {
            "ev-1": "met",
        },
    }

    assert evidence.keyword_additions == {
        "ev-1": "SQL",
    }


def test_keyword_equivalence_is_case_insensitive():
    evidence = build_evidence(
        "Skills: sql",
        [requirement("structured query language")],
    )

    assert evidence.requirement_support == {
        "req-skill": {
            "ev-1": "met",
        },
    }

    assert evidence.keyword_additions == {
        "ev-1": "Structured Query Language",
    }


def test_existing_exact_keyword_needs_no_addition():
    evidence = build_evidence(
        "Skills: SQL",
        [requirement("SQL")],
    )

    assert evidence.keyword_additions == {}

    assert "add_keyword" not in (evidence.suggestion_permissions["ev-1"])


def test_learning_does_not_authorize_keyword_addition():
    evidence = build_evidence(
        "Learning: SQL",
        [requirement("Structured Query Language")],
    )

    assert evidence.requirement_support == {
        "req-skill": {
            "ev-1": "partly_met",
        },
    }

    assert evidence.keyword_additions == {}

    assert "add_keyword" not in (evidence.suggestion_permissions["ev-1"])


@pytest.mark.parametrize(
    ("cv_text", "keyword"),
    [
        (
            "Skills: SQL",
            "PostgreSQL",
        ),
        (
            "Skills: ML",
            "Machine Learning",
        ),
        (
            "Skills: No SQL",
            "Structured Query Language",
        ),
        (
            "Skills: SQL (no experience)",
            "Structured Query Language",
        ),
        (
            "Skills: MySQL",
            "Structured Query Language",
        ),
    ],
)
def test_unsupported_keyword_is_not_inferred(
    cv_text,
    keyword,
):
    evidence = build_evidence(
        cv_text,
        [requirement(keyword)],
    )

    assert evidence.requirement_support == {
        "req-skill": {},
    }

    assert evidence.keyword_additions == {}


def test_shared_skill_line_does_not_allow_addition():
    evidence = build_evidence(
        "Skills: SQL, Python",
        [requirement("Structured Query Language")],
    )

    assert evidence.requirement_support == {
        "req-skill": {
            "ev-1": "met",
        },
    }

    assert evidence.keyword_additions == {}

    assert "add_keyword" not in (evidence.suggestion_permissions["ev-1"])


def test_existing_keyword_elsewhere_is_not_duplicated():
    evidence = build_evidence(
        "Skills: SQL\nSkills: Structured Query Language",
        [requirement("Structured Query Language")],
    )

    assert evidence.keyword_additions == {}


async def generate_result(
    cv_text,
    requirements,
    suggestions,
):
    fake = FakeLLM(
        [
            json.dumps(
                {
                    "assessments": [
                        {
                            "requirement_id": "req-skill",
                            "status": "met",
                            "evidence_ids": ["ev-1"],
                        },
                    ],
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
    cv_text = "Name: Synthetic Student\r\nSkills: SQL\r\n"

    requirements = [
        requirement("Structured Query Language"),
    ]

    result, fake = await generate_result(
        cv_text,
        requirements,
        [
            {
                "kind": "add_keyword",
                "evidence_ids": ["ev-1"],
            },
            {
                "kind": "highlight",
                "evidence_ids": ["ev-1"],
            },
        ],
    )

    return cv_text, requirements, result, fake


def test_gateway_preserves_authorized_keyword(
    adaptation,
):
    _, _, result, fake = adaptation

    assert [suggestion.kind for suggestion in result.draft.suggestions] == [
        "add_keyword",
        "highlight",
    ]

    assert len(fake.calls) == 1


def test_keyword_available_in_minimized_prompt(
    adaptation,
):
    _, _, _, fake = adaptation

    payload = json.loads(
        fake.calls[0]["messages"][-1]["content"],
    )

    assert payload["keyword_additions"] == {
        "ev-1": "Structured Query Language",
    }

    assert "Synthetic Student" not in json.dumps(payload)


def test_rejecting_keyword_preserves_original(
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


def test_accepting_keyword_preserves_original_qualification(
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
        "Name: Synthetic Student\r\nSkills: SQL (Structured Query Language)\r\n"
    )

    assert not any(segment.highlighted for segment in segments)


def test_accepting_highlight_does_not_add_keyword(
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

    assert [segment.text for segment in segments if segment.highlighted] == ["Skills: SQL"]


def test_keyword_and_highlight_can_be_combined(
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
        "Name: Synthetic Student\r\nSkills: SQL (Structured Query Language)\r\n"
    )

    assert (
        "".join(segment.text for segment in segments if segment.highlighted)
        == "Skills: SQL (Structured Query Language)"
    )


def test_tampered_keyword_is_rejected(
    adaptation,
):
    cv_text, requirements, result, _ = adaptation

    result.evidence.keyword_additions["ev-1"] = "Advanced PostgreSQL Expert"

    with pytest.raises(ValueError):
        build_adaptation_preview(
            cv_text,
            requirements,
            result,
            accepted_indices={0},
        )


async def test_unauthorized_keyword_suggestion_is_discarded():
    result, _ = await generate_result(
        "Skills: Python",
        [requirement("Python")],
        [
            {
                "kind": "add_keyword",
                "evidence_ids": ["ev-1"],
            },
        ],
    )

    assert result.draft.suggestions == []


async def test_keyword_follows_reordered_section():
    cv_text = "Education\nDegree: bachelor\n\nSkills\nSkills: SQL"

    requirements = [
        requirement("Structured Query Language"),
    ]

    fake = FakeLLM(
        [
            json.dumps(
                {
                    "assessments": [
                        {
                            "requirement_id": "req-skill",
                            "status": "met",
                            "evidence_ids": ["ev-2"],
                        },
                    ],
                    "suggestions": [
                        {
                            "kind": "reorder_section",
                            "evidence_ids": ["ev-2"],
                        },
                        {
                            "kind": "add_keyword",
                            "evidence_ids": ["ev-2"],
                        },
                    ],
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

    segments = build_adaptation_preview(
        cv_text,
        requirements,
        result,
        accepted_indices={0, 1},
    )

    assert "".join(segment.text for segment in segments) == (
        "Skills\nSkills: SQL (Structured Query Language)\n\nEducation\nDegree: bachelor"
    )


def test_repeated_evidence_authorizes_keyword_only_once():
    evidence = build_evidence(
        "Skills: SQL\nSkills: SQL",
        [requirement("Structured Query Language")],
    )

    assert evidence.requirement_support == {
        "req-skill": {
            "ev-1": "met",
            "ev-2": "met",
        },
    }

    assert evidence.keyword_additions == {
        "ev-1": "Structured Query Language",
    }

    assert "add_keyword" in (evidence.suggestion_permissions["ev-1"])

    assert "add_keyword" not in (evidence.suggestion_permissions["ev-2"])


def test_keyword_existing_in_other_content_is_not_duplicated():
    evidence = build_evidence(
        "Skills: SQL\nCompleted a Structured Query Language course.",
        [requirement("Structured Query Language")],
    )

    assert evidence.requirement_support == {
        "req-skill": {
            "ev-1": "met",
        },
    }

    assert evidence.keyword_additions == {}

    assert "add_keyword" not in (evidence.suggestion_permissions["ev-1"])
