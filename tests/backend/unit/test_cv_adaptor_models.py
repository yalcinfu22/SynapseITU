"""CV Adaptor output schema tests (WBS-4.1, FR-22, NFR-22)."""

from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.cv_adaptor.models import AdaptationDraft


@pytest.fixture
def valid_draft():
    return {
        "assessments": [
            {
                "requirement_id": "req-1",
                "status": "met",
                "evidence_ids": ["evidence-1"],
            },
            {
                "requirement_id": "req-2",
                "status": "partly_met",
                "evidence_ids": ["evidence-2"],
            },
            {
                "requirement_id": "req-3",
                "status": "missing",
                "evidence_ids": [],
            },
        ],
        "suggestions": [
            {
                "kind": "highlight",
                "evidence_ids": ["evidence-1"],
            },
        ],
    }


def test_valid_adaptation_draft(valid_draft):
    result = AdaptationDraft.model_validate(valid_draft)

    assert len(result.assessments) == 3
    assert len(result.suggestions) == 1

    assert result.assessments[0].status == "met"
    assert result.assessments[1].status == "partly_met"
    assert result.assessments[2].status == "missing"

    assert result.model_dump() == valid_draft


@pytest.mark.parametrize(
    "kind",
    [
        "reorder_section",
        "highlight",
        "add_keyword",
        "reword",
    ],
)
def test_supported_suggestion_kinds(valid_draft, kind):
    data = deepcopy(valid_draft)
    data["suggestions"][0]["kind"] = kind

    result = AdaptationDraft.model_validate(data)

    assert result.suggestions[0].kind == kind


@pytest.mark.parametrize(
    "status",
    ["eligible", "unknown", "complete", True, None],
)
def test_invalid_assessment_status_is_rejected(
    valid_draft,
    status,
):
    valid_draft["assessments"][0]["status"] = status

    with pytest.raises(ValidationError):
        AdaptationDraft.model_validate(valid_draft)


def test_unknown_suggestion_kind_is_rejected(valid_draft):
    valid_draft["suggestions"][0]["kind"] = "invent_experience"

    with pytest.raises(ValidationError):
        AdaptationDraft.model_validate(valid_draft)


def test_suggestion_requires_evidence(valid_draft):
    valid_draft["suggestions"][0]["evidence_ids"] = []

    with pytest.raises(ValidationError):
        AdaptationDraft.model_validate(valid_draft)


def test_empty_requirement_id_is_rejected(valid_draft):
    valid_draft["assessments"][0]["requirement_id"] = ""

    with pytest.raises(ValidationError):
        AdaptationDraft.model_validate(valid_draft)


def test_unexpected_root_field_is_rejected(valid_draft):
    valid_draft["student_name"] = "Synthetic Student"

    with pytest.raises(ValidationError):
        AdaptationDraft.model_validate(valid_draft)


def test_unrestricted_replacement_text_is_rejected(valid_draft):
    valid_draft["suggestions"][0]["replacement_text"] = (
        "Five years of experience that the student does not have."
    )

    with pytest.raises(ValidationError):
        AdaptationDraft.model_validate(valid_draft)


def test_missing_assessments_field_is_rejected(valid_draft):
    del valid_draft["assessments"]

    with pytest.raises(ValidationError):
        AdaptationDraft.model_validate(valid_draft)


def test_empty_suggestions_are_allowed(valid_draft):
    valid_draft["suggestions"] = []

    result = AdaptationDraft.model_validate(valid_draft)

    assert result.suggestions == []
