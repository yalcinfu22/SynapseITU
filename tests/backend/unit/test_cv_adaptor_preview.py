"""Source-preserving CV adaptation tests (FR-23, NFR-23)."""

import pytest

from app.cv_adaptor.evidence import build_evidence
from app.cv_adaptor.models import AdaptationDraft
from app.cv_adaptor.preview import build_highlight_preview
from app.cv_adaptor.service import AdaptationResult
from app.eligibility.models import Requirement


@pytest.fixture
def cv_text():
    return "Name: Example A\r\nSkills: Python\r\nLearning: Docker\r\n"


@pytest.fixture
def requirements():
    return [
        Requirement(
            id="req-python",
            rule_type="skill",
            threshold={"skill": "Python"},
        ),
        Requirement(
            id="req-docker",
            rule_type="skill",
            threshold={"skill": "Docker"},
            must_have=False,
        ),
    ]


@pytest.fixture
def result(cv_text, requirements):
    evidence = build_evidence(
        cv_text,
        requirements,
    )

    draft = AdaptationDraft.model_validate(
        {
            "assessments": [
                {
                    "requirement_id": "req-python",
                    "status": "met",
                    "evidence_ids": ["ev-1"],
                },
                {
                    "requirement_id": "req-docker",
                    "status": "partly_met",
                    "evidence_ids": ["ev-2"],
                },
            ],
            "suggestions": [
                {
                    "kind": "highlight",
                    "evidence_ids": ["ev-1"],
                },
                {
                    "kind": "highlight",
                    "evidence_ids": ["ev-2"],
                },
            ],
        }
    )

    return AdaptationResult(
        draft=draft,
        evidence=evidence,
    )


def test_evidence_retains_original_source_spans(
    cv_text,
    requirements,
):
    evidence = build_evidence(
        cv_text,
        requirements,
    )

    assert set(evidence.source_spans) == {
        "ev-1",
        "ev-2",
    }

    start, end = evidence.source_spans["ev-1"]

    assert cv_text[start:end] == "Skills: Python"

    start, end = evidence.source_spans["ev-2"]

    assert cv_text[start:end] == "Learning: Docker"


def test_evidence_on_same_line_shares_source_span(
    requirements,
):
    text = "Skills: Python, Docker"

    evidence = build_evidence(
        text,
        requirements,
    )

    assert evidence.source_spans["ev-1"] == evidence.source_spans["ev-2"]


def test_repeated_lines_retain_distinct_positions(
    requirements,
):
    text = "Skills: Python\nSkills: Python"

    evidence = build_evidence(
        text,
        requirements,
    )

    first = evidence.source_spans["ev-1"]
    second = evidence.source_spans["ev-2"]

    assert first != second

    assert text[first[0] : first[1]] == "Skills: Python"
    assert text[second[0] : second[1]] == "Skills: Python"


def test_no_accepted_suggestions_preserves_original(
    cv_text,
    requirements,
    result,
):
    segments = build_highlight_preview(
        cv_text,
        requirements,
        result,
        accepted_indices=set(),
    )

    assert "".join(segment.text for segment in segments) == cv_text

    assert not any(segment.highlighted for segment in segments)


def test_only_accepted_suggestion_is_highlighted(
    cv_text,
    requirements,
    result,
):
    segments = build_highlight_preview(
        cv_text,
        requirements,
        result,
        accepted_indices={0},
    )

    highlighted = [segment.text for segment in segments if segment.highlighted]

    assert highlighted == ["Skills: Python"]

    assert "".join(segment.text for segment in segments) == cv_text


def test_all_accepted_preserve_learning_context(
    cv_text,
    requirements,
    result,
):
    segments = build_highlight_preview(
        cv_text,
        requirements,
        result,
        accepted_indices={0, 1},
    )

    highlighted = [segment.text for segment in segments if segment.highlighted]

    assert highlighted == [
        "Skills: Python",
        "Learning: Docker",
    ]

    assert "".join(segment.text for segment in segments) == cv_text


@pytest.mark.parametrize(
    "invalid_index",
    [-1, 2, True],
)
def test_invalid_suggestion_index_is_rejected(
    cv_text,
    requirements,
    result,
    invalid_index,
):
    with pytest.raises(ValueError):
        build_highlight_preview(
            cv_text,
            requirements,
            result,
            accepted_indices={invalid_index},
        )


def test_changed_cv_invalidates_previous_adaptation(
    cv_text,
    requirements,
    result,
):
    changed = cv_text.replace(
        "Example A",
        "Example B",
    )

    with pytest.raises(ValueError):
        build_highlight_preview(
            changed,
            requirements,
            result,
            accepted_indices={0},
        )


def test_unsupported_edit_cannot_be_applied(
    cv_text,
    requirements,
    result,
):
    result.draft.suggestions[0].kind = "reword"

    with pytest.raises(ValueError):
        build_highlight_preview(
            cv_text,
            requirements,
            result,
            accepted_indices={0},
        )


def test_tampered_source_span_is_rejected(
    cv_text,
    requirements,
    result,
):
    result.evidence.source_spans["ev-1"] = (
        0,
        len(cv_text),
    )

    with pytest.raises(ValueError):
        build_highlight_preview(
            cv_text,
            requirements,
            result,
            accepted_indices={0},
        )


@pytest.mark.parametrize(
    ("text", "accepted", "expected"),
    [
        ("Skills: Python, Docker", {0}, ["Python"]),
        ("Skills: Python, Docker", {1}, ["Docker"]),
        ("Name: A\r\n  Skill:  Python ,\tDocker  \r\n", {1}, ["Docker"]),
        ("Skills: Python, Docker, Rust", {0, 1}, ["Python", "Docker"]),
        ("Learning: Python, Docker", {1}, ["Docker"]),
    ],
)
def test_shared_line_highlights_only_selected_terms(text, accepted, expected, requirements, result):
    data = result.draft.model_dump()
    for assessment in data["assessments"]:
        assessment["status"] = "partly_met" if text.startswith("Learning:") else "met"

    shared_result = AdaptationResult(
        draft=AdaptationDraft.model_validate(data),
        evidence=build_evidence(text, requirements),
    )
    segments = build_highlight_preview(text, requirements, shared_result, accepted_indices=accepted)

    assert "".join(segment.text for segment in segments) == text
    assert [segment.text for segment in segments if segment.highlighted] == expected


def test_shared_line_tracks_repeated_terms_by_position(requirements, result):
    text = "Skills: Python, Docker, Python"
    draft = result.draft.model_copy(deep=True)
    draft.assessments[1].status = "met"
    draft.suggestions[0].evidence_ids = ["ev-3"]
    shared_result = AdaptationResult(draft=draft, evidence=build_evidence(text, requirements))

    segments = build_highlight_preview(text, requirements, shared_result, accepted_indices={0})

    assert [(s.text, s.highlighted) for s in segments] == [
        ("Skills: Python, Docker, ", False),
        ("Python", True),
    ]


def test_conflicting_decisions_for_the_same_evidence_are_rejected(cv_text, requirements, result):
    result.draft.suggestions[1].evidence_ids = ["ev-1", "ev-2"]
    with pytest.raises(ValueError, match="overlap"):
        build_highlight_preview(cv_text, requirements, result, accepted_indices={0})


def test_accepted_shared_line_is_highlighted_once(
    requirements,
    result,
):
    text = "Skills: Python, Docker"

    evidence = build_evidence(
        text,
        requirements,
    )

    data = result.draft.model_dump()
    data["assessments"][1]["status"] = "met"

    shared_result = AdaptationResult(
        draft=AdaptationDraft.model_validate(data),
        evidence=evidence,
    )

    segments = build_highlight_preview(
        text,
        requirements,
        shared_result,
        accepted_indices={0, 1},
    )

    assert len(segments) == 1
    assert segments[0].highlighted is True
    assert segments[0].text == text
