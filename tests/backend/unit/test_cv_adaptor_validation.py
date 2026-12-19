"""CV Adaptor grounding tests (FR-22, NFR-23)."""

import pytest

from app.cv_adaptor.models import AdaptationDraft
from app.cv_adaptor.validation import validate_draft


@pytest.fixture
def draft():
    return AdaptationDraft.model_validate(
        {
            "assessments": [
                {
                    "requirement_id": "req-python",
                    "status": "met",
                    "evidence_ids": ["ev-python"],
                },
                {
                    "requirement_id": "req-ml",
                    "status": "partly_met",
                    "evidence_ids": ["ev-ml"],
                },
                {
                    "requirement_id": "req-kubernetes",
                    "status": "missing",
                    "evidence_ids": [],
                },
            ],
            "suggestions": [
                {
                    "kind": "highlight",
                    "evidence_ids": ["ev-python"],
                },
            ],
        }
    )


@pytest.fixture
def requirement_support():
    """Locally established evidence strength for each requirement."""
    return {
        "req-python": {
            "ev-python": "met",
        },
        "req-ml": {
            "ev-ml": "partly_met",
        },
        "req-kubernetes": {},
    }


@pytest.fixture
def suggestion_permissions():
    """Permitted suggestion categories for each evidence item."""
    return {
        "ev-python": {
            "highlight",
            "reorder_section",
            "add_keyword",
            "reword",
        },
        "ev-ml": {
            "highlight",
        },
    }


def test_valid_grounded_draft(
    draft,
    requirement_support,
    suggestion_permissions,
):
    result = validate_draft(
        draft,
        requirement_support=requirement_support,
        suggestion_permissions=suggestion_permissions,
    )

    assert result == draft


@pytest.mark.parametrize(
    "changes",
    [
        {"requirement_id": "req-unknown"},
        {"status": "missing"},
        {"status": "missing", "evidence_ids": []},
        {"status": "partly_met"},
        {"evidence_ids": []},
        {"evidence_ids": ["ev-unknown"]},
        {"evidence_ids": ["ev-python", "ev-python"]},
    ],
)
def test_invalid_assessment_is_rejected(
    draft,
    requirement_support,
    suggestion_permissions,
    changes,
):
    data = draft.model_dump()
    data["assessments"][0].update(changes)
    invalid = AdaptationDraft.model_validate(data)

    with pytest.raises(ValueError):
        validate_draft(
            invalid,
            requirement_support=requirement_support,
            suggestion_permissions=suggestion_permissions,
        )


def test_missing_requirement_is_rejected(
    draft,
    requirement_support,
    suggestion_permissions,
):
    data = draft.model_dump()
    data["assessments"].pop()
    invalid = AdaptationDraft.model_validate(data)

    with pytest.raises(ValueError):
        validate_draft(
            invalid,
            requirement_support=requirement_support,
            suggestion_permissions=suggestion_permissions,
        )


def test_duplicate_requirement_is_rejected(
    draft,
    requirement_support,
    suggestion_permissions,
):
    data = draft.model_dump()
    data["assessments"].append(data["assessments"][0])
    invalid = AdaptationDraft.model_validate(data)

    with pytest.raises(ValueError):
        validate_draft(
            invalid,
            requirement_support=requirement_support,
            suggestion_permissions=suggestion_permissions,
        )


def test_partial_evidence_cannot_claim_full_match(
    draft,
    requirement_support,
    suggestion_permissions,
):
    data = draft.model_dump()
    data["assessments"][1]["status"] = "met"
    invalid = AdaptationDraft.model_validate(data)

    with pytest.raises(ValueError):
        validate_draft(
            invalid,
            requirement_support=requirement_support,
            suggestion_permissions=suggestion_permissions,
        )


def test_unrelated_evidence_cannot_support_requirement(
    draft,
    requirement_support,
    suggestion_permissions,
):
    data = draft.model_dump()
    data["assessments"][0]["evidence_ids"] = ["ev-ml"]
    invalid = AdaptationDraft.model_validate(data)

    with pytest.raises(ValueError):
        validate_draft(
            invalid,
            requirement_support=requirement_support,
            suggestion_permissions=suggestion_permissions,
        )


@pytest.mark.parametrize(
    ("kind", "evidence_ids"),
    [
        ("highlight", ["ev-unknown"]),
        ("add_keyword", ["ev-ml"]),
        ("reword", ["ev-python", "ev-ml"]),
        ("highlight", ["ev-python", "ev-python"]),
    ],
)
def test_unsupported_suggestions_are_discarded(
    draft,
    requirement_support,
    suggestion_permissions,
    kind,
    evidence_ids,
):
    data = draft.model_dump()
    data["suggestions"].append(
        {
            "kind": kind,
            "evidence_ids": evidence_ids,
        }
    )
    proposed = AdaptationDraft.model_validate(data)

    result = validate_draft(
        proposed,
        requirement_support=requirement_support,
        suggestion_permissions=suggestion_permissions,
    )

    assert result.suggestions == draft.suggestions
    assert result.assessments == draft.assessments

    # Validation must not mutate the original proposal.
    assert len(proposed.suggestions) == 2


def test_duplicate_suggestions_are_removed(
    draft,
    requirement_support,
    suggestion_permissions,
):
    data = draft.model_dump()
    data["suggestions"].append(data["suggestions"][0])
    proposed = AdaptationDraft.model_validate(data)

    result = validate_draft(
        proposed,
        requirement_support=requirement_support,
        suggestion_permissions=suggestion_permissions,
    )

    assert result.suggestions == draft.suggestions


def test_all_unsupported_suggestions_can_be_discarded(
    draft,
    requirement_support,
    suggestion_permissions,
):
    data = draft.model_dump()
    data["suggestions"] = [
        {
            "kind": "highlight",
            "evidence_ids": ["ev-unknown"],
        }
    ]
    proposed = AdaptationDraft.model_validate(data)

    result = validate_draft(
        proposed,
        requirement_support=requirement_support,
        suggestion_permissions=suggestion_permissions,
    )

    assert result.suggestions == []
    assert result.assessments == draft.assessments
