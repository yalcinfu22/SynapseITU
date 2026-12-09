"""Integrated CV editing tests (FR-22, FR-23, NFR-23)."""

import json

import pytest

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.cv_adaptor.evidence import build_evidence
from app.cv_adaptor.preview import build_adaptation_preview
from app.cv_adaptor.service import CvAdaptorService
from app.eligibility.models import Requirement


@pytest.fixture
def cv_text():
    return (
        "Name: Synthetic Student\n"
        "\n"
        "Education\n"
        "Degree: bachelor\n"
        "\n"
        "Skills\n"
        "Skills: Python\n"
        "\n"
        "Languages\n"
        "Language: en B2"
    )


@pytest.fixture
def requirements():
    return [
        Requirement(
            id="req-python",
            rule_type="skill",
            threshold={"skill": "Python"},
        ),
        Requirement(
            id="req-english",
            rule_type="language",
            threshold={
                "code": "en",
                "min": "B2",
            },
            must_have=False,
        ),
    ]


@pytest.fixture
def assessments():
    return [
        {
            "requirement_id": "req-python",
            "status": "met",
            "evidence_ids": ["ev-2"],
        },
        {
            "requirement_id": "req-english",
            "status": "met",
            "evidence_ids": ["ev-3"],
        },
    ]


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
async def adaptation(
    cv_text,
    requirements,
    assessments,
):
    result, _ = await generate_result(
        cv_text,
        requirements,
        assessments,
        [
            {
                "kind": "reorder_section",
                "evidence_ids": ["ev-2"],
            },
            {
                "kind": "highlight",
                "evidence_ids": ["ev-2"],
            },
        ],
    )

    return result


def test_reorder_permission_for_valid_section(
    cv_text,
    requirements,
):
    evidence = build_evidence(
        cv_text,
        requirements,
    )

    assert evidence.suggestion_permissions["ev-2"] == {
        "highlight",
        "reorder_section",
    }


def test_unstructured_cv_does_not_allow_reordering(
    requirements,
):
    evidence = build_evidence(
        "Skills: Python",
        requirements,
    )

    assert evidence.suggestion_permissions["ev-1"] == {
        "highlight",
    }


def test_first_section_does_not_allow_noop_reordering(
    requirements,
):
    evidence = build_evidence(
        "Skills\nSkills: Python\n\nLanguages\nLanguage: en B2",
        requirements,
    )

    assert "reorder_section" not in (evidence.suggestion_permissions["ev-1"])


async def test_gateway_preserves_supported_reorder(
    adaptation,
):
    assert [suggestion.kind for suggestion in adaptation.draft.suggestions] == [
        "reorder_section",
        "highlight",
    ]


async def test_multi_evidence_reorder_is_discarded(
    cv_text,
    requirements,
    assessments,
):
    result, _ = await generate_result(
        cv_text,
        requirements,
        assessments,
        [
            {
                "kind": "reorder_section",
                "evidence_ids": ["ev-2", "ev-3"],
            },
        ],
    )

    assert result.draft.suggestions == []


def test_rejecting_all_operations_preserves_original(
    cv_text,
    requirements,
    adaptation,
):
    segments = build_adaptation_preview(
        cv_text,
        requirements,
        adaptation,
        accepted_indices=set(),
    )

    assert "".join(segment.text for segment in segments) == cv_text

    assert not any(segment.highlighted for segment in segments)


def test_accept_only_highlight(
    cv_text,
    requirements,
    adaptation,
):
    segments = build_adaptation_preview(
        cv_text,
        requirements,
        adaptation,
        accepted_indices={1},
    )

    assert "".join(segment.text for segment in segments) == cv_text

    assert [segment.text for segment in segments if segment.highlighted] == ["Skills: Python"]


def test_accept_only_reordering(
    cv_text,
    requirements,
    adaptation,
):
    segments = build_adaptation_preview(
        cv_text,
        requirements,
        adaptation,
        accepted_indices={0},
    )

    assert "".join(segment.text for segment in segments) == (
        "Name: Synthetic Student\n"
        "\n"
        "Skills\n"
        "Skills: Python\n"
        "\n"
        "Education\n"
        "Degree: bachelor\n"
        "\n"
        "Languages\n"
        "Language: en B2"
    )

    assert not any(segment.highlighted for segment in segments)


def test_highlight_follows_reordered_section(
    cv_text,
    requirements,
    adaptation,
):
    segments = build_adaptation_preview(
        cv_text,
        requirements,
        adaptation,
        accepted_indices={0, 1},
    )

    text = "".join(segment.text for segment in segments)

    assert text.index("Skills\n") < text.index("Education\n")

    assert [segment.text for segment in segments if segment.highlighted] == ["Skills: Python"]

    assert sorted(text) == sorted(cv_text)


async def test_conflicting_reorder_operations_are_rejected(
    cv_text,
    requirements,
    assessments,
):
    result, _ = await generate_result(
        cv_text,
        requirements,
        assessments,
        [
            {
                "kind": "reorder_section",
                "evidence_ids": ["ev-2"],
            },
            {
                "kind": "reorder_section",
                "evidence_ids": ["ev-3"],
            },
        ],
    )

    assert len(result.draft.suggestions) == 2

    with pytest.raises(ValueError):
        build_adaptation_preview(
            cv_text,
            requirements,
            result,
            accepted_indices={0, 1},
        )


def test_changed_source_rejects_reordering(
    cv_text,
    requirements,
    adaptation,
):
    changed = cv_text.replace(
        "Python",
        "Docker",
    )

    with pytest.raises(ValueError):
        build_adaptation_preview(
            changed,
            requirements,
            adaptation,
            accepted_indices={0},
        )


async def test_repeated_text_highlights_correct_original_occurrence(
    cv_text,
    requirements,
):
    text = cv_text.replace(
        "Degree: bachelor\n",
        "Degree: bachelor\nSkills: Python\n",
    )

    result, _ = await generate_result(
        text,
        requirements,
        [
            {
                "requirement_id": "req-python",
                "status": "met",
                "evidence_ids": ["ev-3"],
            },
            {
                "requirement_id": "req-english",
                "status": "met",
                "evidence_ids": ["ev-4"],
            },
        ],
        [
            {
                "kind": "reorder_section",
                "evidence_ids": ["ev-3"],
            },
            {
                "kind": "highlight",
                "evidence_ids": ["ev-2"],
            },
        ],
    )

    assert len(result.draft.suggestions) == 2

    segments = build_adaptation_preview(
        text,
        requirements,
        result,
        accepted_indices={0, 1},
    )

    rendered = "".join(segment.text for segment in segments)

    highlighted_indices = [index for index, segment in enumerate(segments) if segment.highlighted]

    assert len(highlighted_indices) == 1

    highlighted_index = highlighted_indices[0]

    highlighted_start = sum(len(segment.text) for segment in segments[:highlighted_index])

    assert segments[highlighted_index].text == "Skills: Python"

    assert highlighted_start == rendered.index(
        "Skills: Python",
        rendered.index("Education\n"),
    )

    assert highlighted_start != rendered.index("Skills: Python")

    assert sorted(rendered) == sorted(text)
