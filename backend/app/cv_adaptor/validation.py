"""Evidence grounding for CV adaptations (FR-22, NFR-23)."""

from collections.abc import Mapping, Set
from typing import Literal

from app.cv_adaptor.models import (
    AdaptationDraft,
    AssessmentStatus,
    SuggestionDraft,
    SuggestionKind,
)

EvidenceStrength = Literal["met", "partly_met"]

RequirementSupport = Mapping[
    str,
    Mapping[str, EvidenceStrength],
]

SuggestionPermissions = Mapping[
    str,
    Set[SuggestionKind],
]


def _supported_status(
    support: Mapping[str, EvidenceStrength],
) -> AssessmentStatus:
    """Determine the strongest independently supported assessment."""

    if "met" in support.values():
        return "met"

    if "partly_met" in support.values():
        return "partly_met"

    return "missing"


def validate_draft(
    draft: AdaptationDraft,
    *,
    requirement_support: RequirementSupport,
    suggestion_permissions: SuggestionPermissions,
) -> AdaptationDraft:
    """Validate assessments and discard unsupported suggestions.

    Evidence permissions must originate from trusted local
    validation, never from the LLM response itself.

    Invalid assessments invalidate the entire adaptation.
    Unsupported suggestions are discarded individually.
    """

    draft = AdaptationDraft.model_validate(
        draft.model_dump(),
    )

    expected_ids = set(requirement_support)

    received_ids = [assessment.requirement_id for assessment in draft.assessments]

    if len(received_ids) != len(set(received_ids)):
        raise ValueError("Duplicate requirement assessment.")

    if set(received_ids) != expected_ids:
        raise ValueError("Incomplete or unknown requirement coverage.")

    for assessment in draft.assessments:
        support = requirement_support[assessment.requirement_id]

        evidence_ids = assessment.evidence_ids

        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("Duplicate assessment evidence.")

        if any(evidence_id not in support for evidence_id in evidence_ids):
            raise ValueError("Unsupported assessment evidence.")

        expected_status = _supported_status(support)

        if assessment.status != expected_status:
            raise ValueError("Unsupported assessment status.")

        selected_support = {evidence_id: support[evidence_id] for evidence_id in evidence_ids}

        if _supported_status(selected_support) != assessment.status:
            raise ValueError("Selected evidence does not support assessment status.")

    valid_suggestions: list[SuggestionDraft] = []

    seen: set[tuple[SuggestionKind, frozenset[str]]] = set()

    for suggestion in draft.suggestions:
        evidence_ids = suggestion.evidence_ids

        # Each text-changing operation must reference
        # exactly one independently authorized source item.
        if (
            suggestion.kind
            in {
                "reorder_section",
                "add_keyword",
                "reword",
            }
            and len(evidence_ids) != 1
        ):
            continue

        if len(evidence_ids) != len(set(evidence_ids)):
            continue

        if any(
            suggestion.kind
            not in suggestion_permissions.get(
                evidence_id,
                frozenset(),
            )
            for evidence_id in evidence_ids
        ):
            continue

        signature = (
            suggestion.kind,
            frozenset(evidence_ids),
        )

        if signature in seen:
            continue

        seen.add(signature)

        valid_suggestions.append(suggestion)

    return AdaptationDraft(
        assessments=draft.assessments,
        suggestions=valid_suggestions,
    )
