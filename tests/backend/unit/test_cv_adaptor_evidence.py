"""Independent CV evidence extraction tests (FR-22, NFR-23)."""

import pytest

from app.cv_adaptor.evidence import build_evidence
from app.eligibility.models import Requirement


def requirement(
    rule_type="skill",
    threshold=None,
    requirement_id="req-1",
):
    return Requirement(
        id=requirement_id,
        rule_type=rule_type,
        threshold=(threshold if threshold is not None else {"skill": "Python"}),
    )


def test_explicit_skill_supports_requirement():
    result = build_evidence(
        "Skills: Python, PostgreSQL",
        [requirement()],
    )

    support = result.requirement_support["req-1"]

    assert list(support.values()) == ["met"]

    evidence_id = next(iter(support))

    assert evidence_id in result.excerpts
    assert "Python" in result.excerpts[evidence_id]

    assert "highlight" in (result.suggestion_permissions[evidence_id])


def test_learning_skill_is_only_partly_met():
    result = build_evidence(
        "Learning: Python",
        [requirement()],
    )

    assert list(result.requirement_support["req-1"].values()) == ["partly_met"]


def test_missing_skill_has_no_support():
    result = build_evidence(
        "Skills: PostgreSQL",
        [requirement()],
    )

    assert result.requirement_support == {
        "req-1": {},
    }


def test_skill_matching_is_case_insensitive():
    result = build_evidence(
        "Skills: python",
        [requirement()],
    )

    assert list(result.requirement_support["req-1"].values()) == ["met"]


def test_skill_matching_does_not_use_substrings():
    result = build_evidence(
        "Skills: JavaScript",
        [
            requirement(
                threshold={"skill": "Java"},
            ),
        ],
    )

    assert result.requirement_support["req-1"] == {}


@pytest.mark.parametrize(
    "cv_text",
    [
        "No experience with Python.",
        "Skills: No Python",
        "Skills: Python (not experienced)",
        "Interested in learning Python.",
        "Requirements: Python",
    ],
)
def test_unsupported_skill_claims_are_not_inferred(cv_text):
    result = build_evidence(
        cv_text,
        [requirement()],
    )

    assert result.requirement_support["req-1"] == {}


@pytest.mark.parametrize(
    ("degree", "expected"),
    [
        ("bachelor_student", "partly_met"),
        ("bachelor", "met"),
        ("master", "met"),
    ],
)
def test_degree_requirement_uses_ordered_levels(
    degree,
    expected,
):
    result = build_evidence(
        f"Degree: {degree}",
        [
            requirement(
                rule_type="degree_level",
                threshold={"min": "bachelor"},
            ),
        ],
    )

    assert list(result.requirement_support["req-1"].values()) == [expected]


def test_field_of_study_matches_allowed_field():
    result = build_evidence(
        "Field: Computer Engineering",
        [
            requirement(
                rule_type="field_of_study",
                threshold={
                    "fields": ["Computer Engineering"],
                },
            ),
        ],
    )

    assert list(result.requirement_support["req-1"].values()) == ["met"]


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        ("B1", "partly_met"),
        ("B2", "met"),
        ("C1", "met"),
    ],
)
def test_language_requirement_uses_cefr_levels(
    level,
    expected,
):
    result = build_evidence(
        f"Language: en {level}",
        [
            requirement(
                rule_type="language",
                threshold={
                    "code": "en",
                    "min": "B2",
                },
            ),
        ],
    )

    assert list(result.requirement_support["req-1"].values()) == [expected]


@pytest.mark.parametrize(
    ("grade", "expected"),
    [
        ("3.4/4.0", "met"),
        ("2.5/4.0", "partly_met"),
        ("85/100", None),
    ],
)
def test_grade_requirement_uses_matching_scale(
    grade,
    expected,
):
    result = build_evidence(
        f"Grade: {grade}",
        [
            requirement(
                rule_type="grade",
                threshold={
                    "min": 3.0,
                    "scale": 4.0,
                },
            ),
        ],
    )

    support = result.requirement_support["req-1"]

    if expected is None:
        assert support == {}
    else:
        assert list(support.values()) == [expected]


def test_irrelevant_and_contact_text_is_not_returned():
    result = build_evidence(
        "Name: Synthetic Student\n"
        "Email: private@example.test\n"
        "Phone: +90 555 123 4567\n"
        "Skills: Python, Photoshop",
        [requirement()],
    )

    excerpts = " ".join(result.excerpts.values())

    assert "Python" in excerpts
    assert "Photoshop" not in excerpts
    assert "Synthetic Student" not in excerpts
    assert "private@example.test" not in excerpts
    assert "555" not in excerpts


def test_every_requirement_has_support_entry():
    result = build_evidence(
        "Skills: Python",
        [
            requirement(
                requirement_id="req-python",
            ),
            requirement(
                threshold={"skill": "Docker"},
                requirement_id="req-docker",
            ),
        ],
    )

    assert set(result.requirement_support) == {
        "req-python",
        "req-docker",
    }

    assert result.requirement_support["req-python"]
    assert result.requirement_support["req-docker"] == {}


def test_duplicate_requirement_ids_are_rejected():
    with pytest.raises(ValueError):
        build_evidence(
            "Skills: Python",
            [
                requirement(),
                requirement(),
            ],
        )


def test_evidence_extraction_is_deterministic():
    cv_text = "Skills: Python, SQL"

    requirements = [requirement()]

    first = build_evidence(cv_text, requirements)
    second = build_evidence(cv_text, requirements)

    assert first == second
