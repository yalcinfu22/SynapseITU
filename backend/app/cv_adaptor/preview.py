"""Evidence-backed CV adaptation previews (FR-23, NFR-23).

Apply independently validated, accepted operations while
preserving qualification meaning and original source context.
"""

from collections.abc import Sequence, Set
from dataclasses import dataclass

from app.cv_adaptor.evidence import EvidenceBundle, build_evidence
from app.cv_adaptor.models import AdaptationDraft
from app.cv_adaptor.operations import reorder_section_ranges
from app.cv_adaptor.service import AdaptationResult
from app.cv_adaptor.validation import validate_draft
from app.eligibility.models import Requirement


@dataclass(frozen=True)
class PreviewSegment:
    """CV text and optional highlight presentation metadata."""

    text: str

    highlighted: bool = False


@dataclass(frozen=True)
class _TextEdit:
    """An authorized edit using original source coordinates."""

    start: int

    end: int

    text: str


def _validate_adaptation(
    cv_text: str,
    requirements: Sequence[Requirement],
    result: AdaptationResult,
) -> tuple[EvidenceBundle, AdaptationDraft]:
    """Rebuild evidence and reject stale or inconsistent results."""

    current_evidence = build_evidence(
        cv_text,
        requirements,
    )

    if current_evidence.source_digest != result.evidence.source_digest:
        raise ValueError("The source CV has changed.")

    if current_evidence.requirements_digest != result.evidence.requirements_digest:
        raise ValueError("The opportunity requirements have changed.")

    if current_evidence != result.evidence:
        raise ValueError("Adaptation evidence is inconsistent.")

    validated = validate_draft(
        result.draft,
        requirement_support=(current_evidence.requirement_support),
        suggestion_permissions=(current_evidence.suggestion_permissions),
    )

    if validated != result.draft:
        raise ValueError("Adaptation contains unsupported suggestions.")

    return current_evidence, validated


def _validate_indices(
    draft: AdaptationDraft,
    accepted_indices: Set[int],
) -> None:
    """Reject invalid and boolean suggestion indices."""

    for index in accepted_indices:
        if type(index) is not int:
            raise ValueError("Invalid suggestion index.")

        if not 0 <= index < len(draft.suggestions):
            raise ValueError("Invalid suggestion index.")


def _highlight_spans(
    cv_text: str,
    evidence: EvidenceBundle,
    draft: AdaptationDraft,
    accepted_indices: Set[int],
) -> list[tuple[int, int]]:
    """Collect accepted highlights in original source coordinates."""

    by_line: dict[tuple[int, int], set[tuple[int, int]]] = {}
    unaccepted_spans: set[tuple[int, int]] = set()

    for index, suggestion in enumerate(draft.suggestions):
        if suggestion.kind != "highlight":
            continue

        for evidence_id in suggestion.evidence_ids:
            span = evidence.highlight_spans[evidence_id]
            if index in accepted_indices:
                line = evidence.source_spans[evidence_id]
                by_line.setdefault(line, set()).add(span)
            else:
                unaccepted_spans.add(span)

    highlights = []
    for line, spans in by_line.items():
        # Only highlight a whole list if every original item was selected.
        # Unmatched skills may have no suggestion at all.
        if len(spans) == cv_text.count(",", *line) + 1:
            highlights.append(line)
        else:
            highlights.extend(spans)

    for start, end in highlights:
        for other_start, other_end in unaccepted_spans:
            if start < other_end and other_start < end:
                raise ValueError("Accepted and unaccepted suggestions overlap.")

    return sorted(highlights)


def _ordered_ranges(
    cv_text: str,
    evidence: EvidenceBundle,
    draft: AdaptationDraft,
    accepted_indices: Set[int],
) -> list[tuple[int, int]]:
    """Determine section order without changing source coordinates."""

    accepted_reorders = []

    for index, suggestion in enumerate(draft.suggestions):
        if suggestion.kind not in {
            "highlight",
            "reorder_section",
            "add_keyword",
            "reword",
        }:
            raise ValueError("Unsupported preview operation.")

        if index in accepted_indices and suggestion.kind == "reorder_section":
            accepted_reorders.append(suggestion)

    if len(accepted_reorders) > 1:
        raise ValueError("Conflicting section reordering operations.")

    if not accepted_reorders:
        return [(0, len(cv_text))]

    suggestion = accepted_reorders[0]

    if len(suggestion.evidence_ids) != 1:
        raise ValueError("Invalid section reordering suggestion.")

    evidence_id = suggestion.evidence_ids[0]

    return reorder_section_ranges(
        cv_text,
        evidence.source_spans[evidence_id],
    )


def _text_edits(
    cv_text: str,
    evidence: EvidenceBundle,
    draft: AdaptationDraft,
    accepted_indices: Set[int],
) -> list[_TextEdit]:
    """Collect authorized keyword additions and rewordings."""

    edits: list[_TextEdit] = []

    added_keywords: set[str] = set()

    edited_spans: set[tuple[int, int]] = set()

    for index, suggestion in enumerate(draft.suggestions):
        if index not in accepted_indices:
            continue

        if suggestion.kind not in {
            "add_keyword",
            "reword",
        }:
            continue

        if len(suggestion.evidence_ids) != 1:
            raise ValueError("Invalid text-edit suggestion.")

        evidence_id = suggestion.evidence_ids[0]

        start, end = evidence.source_spans[evidence_id]

        if not 0 <= start < end <= len(cv_text):
            raise ValueError("Invalid text-edit source span.")

        source_span = (start, end)

        # Do not permit multiple text-changing operations
        # to modify the same source qualification.
        if source_span in edited_spans:
            raise ValueError("Conflicting text-edit operations.")

        edited_spans.add(source_span)

        if suggestion.kind == "add_keyword":
            keyword = evidence.keyword_additions.get(
                evidence_id,
            )

            if keyword is None:
                raise ValueError("Unsupported keyword addition.")

            normalized_keyword = " ".join(keyword.casefold().split())

            if normalized_keyword in added_keywords:
                raise ValueError("Duplicate keyword addition.")

            added_keywords.add(normalized_keyword)

            edits.append(
                _TextEdit(
                    start=end,
                    end=end,
                    text=f" ({keyword})",
                )
            )

        else:
            replacement = evidence.rewordings.get(
                evidence_id,
            )

            if replacement is None:
                raise ValueError("Unsupported rewording.")

            edits.append(
                _TextEdit(
                    start=start,
                    end=end,
                    text=replacement,
                )
            )

    edits.sort(
        key=lambda edit: (edit.start, edit.end),
    )

    for previous, current in zip(
        edits,
        edits[1:],
        strict=False,
    ):
        if current.start < previous.end:
            raise ValueError("Overlapping text-edit operations.")

        if current.start == previous.start:
            raise ValueError("Conflicting text-edit positions.")

    return edits


def _render_text(
    cv_text: str,
    start: int,
    end: int,
    edits: Sequence[_TextEdit],
) -> str:
    """Render a source slice with accepted text edits.

    Insertions belong to the range ending at their position.

    Replacements must belong entirely to one rendered range.
    Partial replacement across boundaries is rejected.
    """

    parts: list[str] = []

    cursor = start

    for edit in edits:
        if edit.start == edit.end:
            # Zero-width edit: keyword insertion.
            if not start < edit.start <= end:
                continue

        else:
            # Nonempty source range: text replacement.
            if edit.end <= start or edit.start >= end:
                continue

            if not (start <= edit.start < edit.end <= end):
                raise ValueError("Text replacement crosses a rendering boundary.")

        if edit.start < cursor:
            raise ValueError("Conflicting text-edit positions.")

        parts.append(
            cv_text[cursor : edit.start],
        )

        parts.append(edit.text)

        cursor = edit.end

    parts.append(
        cv_text[cursor:end],
    )

    return "".join(parts)


def _render_range(
    cv_text: str,
    source_range: tuple[int, int],
    highlights: Sequence[tuple[int, int]],
    edits: Sequence[_TextEdit],
) -> list[PreviewSegment]:
    """Render one original source range with accepted edits."""

    start, end = source_range

    cursor = start

    segments: list[PreviewSegment] = []

    for highlight_start, highlight_end in highlights:
        overlap_start = max(
            start,
            highlight_start,
        )

        overlap_end = min(
            end,
            highlight_end,
        )

        if overlap_start >= overlap_end:
            continue

        if cursor < overlap_start:
            segments.append(
                PreviewSegment(
                    text=_render_text(
                        cv_text,
                        cursor,
                        overlap_start,
                        edits,
                    ),
                )
            )

        segments.append(
            PreviewSegment(
                text=_render_text(
                    cv_text,
                    overlap_start,
                    overlap_end,
                    edits,
                ),
                highlighted=True,
            )
        )

        cursor = overlap_end

    if cursor < end:
        segments.append(
            PreviewSegment(
                text=_render_text(
                    cv_text,
                    cursor,
                    end,
                    edits,
                ),
            )
        )

    return segments


def build_adaptation_preview(
    cv_text: str,
    requirements: Sequence[Requirement],
    result: AdaptationResult,
    *,
    accepted_indices: Set[int],
) -> list[PreviewSegment]:
    """Apply all four supported CV adaptation operations.

    Operations reference original source coordinates.
    Only explicitly accepted, independently authorized
    operations are applied.

    The original CV text itself is never mutated.
    """

    evidence, draft = _validate_adaptation(
        cv_text,
        requirements,
        result,
    )

    _validate_indices(
        draft,
        accepted_indices,
    )

    ranges = _ordered_ranges(
        cv_text,
        evidence,
        draft,
        accepted_indices,
    )

    highlights = _highlight_spans(
        cv_text,
        evidence,
        draft,
        accepted_indices,
    )

    edits = _text_edits(
        cv_text,
        evidence,
        draft,
        accepted_indices,
    )

    for start, end in highlights:
        if not 0 <= start < end <= len(cv_text):
            raise ValueError("Invalid evidence source span.")

    if not accepted_indices:
        return [
            PreviewSegment(text=cv_text),
        ]

    segments: list[PreviewSegment] = []

    for source_range in ranges:
        segments.extend(
            _render_range(
                cv_text,
                source_range,
                highlights,
                edits,
            )
        )

    return segments


def build_highlight_preview(
    cv_text: str,
    requirements: Sequence[Requirement],
    result: AdaptationResult,
    *,
    accepted_indices: Set[int],
) -> list[PreviewSegment]:
    """Backward-compatible interface for highlight-only adaptations."""

    if any(suggestion.kind != "highlight" for suggestion in result.draft.suggestions):
        raise ValueError("Unsupported preview operation.")

    return build_adaptation_preview(
        cv_text,
        requirements,
        result,
        accepted_indices=accepted_indices,
    )
