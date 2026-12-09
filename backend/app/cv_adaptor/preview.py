"""Source-preserving CV adaptation previews (FR-23, NFR-23).

Only accepted and independently validated highlights are applied.
The original CV text is never modified.
"""

from collections.abc import Sequence, Set
from dataclasses import dataclass

from app.cv_adaptor.evidence import build_evidence
from app.cv_adaptor.service import AdaptationResult
from app.cv_adaptor.validation import validate_draft
from app.eligibility.models import Requirement


@dataclass(frozen=True)
class PreviewSegment:
    """An unchanged portion of the CV with presentation metadata."""

    text: str

    highlighted: bool = False


def build_highlight_preview(
    cv_text: str,
    requirements: Sequence[Requirement],
    result: AdaptationResult,
    *,
    accepted_indices: Set[int],
) -> list[PreviewSegment]:
    """Build an accepted-only preview of the original CV.

    Rebuild local evidence before applying any operation.
    Reject stale or inconsistent adaptation data.
    """

    current_evidence = build_evidence(
        cv_text,
        requirements,
    )

    if current_evidence.source_digest != result.evidence.source_digest:
        raise ValueError("The source CV has changed.")

    if current_evidence != result.evidence:
        raise ValueError("Adaptation evidence is inconsistent.")

    validated = validate_draft(
        result.draft,
        requirement_support=(current_evidence.requirement_support),
        suggestion_permissions=(current_evidence.suggestion_permissions),
    )

    if validated != result.draft:
        raise ValueError("Adaptation contains unsupported suggestions.")

    suggestions = validated.suggestions

    for index in accepted_indices:
        if type(index) is not int:
            raise ValueError("Invalid suggestion index.")

        if not 0 <= index < len(suggestions):
            raise ValueError("Invalid suggestion index.")

    accepted_spans: set[tuple[int, int]] = set()
    unaccepted_spans: set[tuple[int, int]] = set()

    for index, suggestion in enumerate(suggestions):
        if suggestion.kind != "highlight":
            raise ValueError("Unsupported preview operation.")

        spans = {
            current_evidence.source_spans[evidence_id] for evidence_id in suggestion.evidence_ids
        }

        if index in accepted_indices:
            accepted_spans.update(spans)
        else:
            unaccepted_spans.update(spans)

    # Do not highlight a shared source region if another
    # suggestion for that region has not been accepted.
    for start, end in accepted_spans:
        for other_start, other_end in unaccepted_spans:
            if start < other_end and other_start < end:
                raise ValueError("Accepted and unaccepted suggestions overlap.")

    if not accepted_spans:
        return [
            PreviewSegment(text=cv_text),
        ]

    merged: list[tuple[int, int]] = []

    for start, end in sorted(accepted_spans):
        if not 0 <= start < end <= len(cv_text):
            raise ValueError("Invalid evidence source span.")

        if merged and start < merged[-1][1]:
            previous_start, previous_end = merged[-1]

            merged[-1] = (
                previous_start,
                max(previous_end, end),
            )
        else:
            merged.append((start, end))

    segments: list[PreviewSegment] = []

    cursor = 0

    for start, end in merged:
        if cursor < start:
            segments.append(
                PreviewSegment(
                    text=cv_text[cursor:start],
                )
            )

        segments.append(
            PreviewSegment(
                text=cv_text[start:end],
                highlighted=True,
            )
        )

        cursor = end

    if cursor < len(cv_text):
        segments.append(
            PreviewSegment(
                text=cv_text[cursor:],
            )
        )

    return segments
