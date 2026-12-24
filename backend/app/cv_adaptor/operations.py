"""Source-preserving CV operations (FR-22, FR-23, NFR-23).

Reorder complete, explicitly identified CV sections without
introducing, removing or rewriting qualifications.
"""

from collections.abc import Iterable
from dataclasses import dataclass

_SECTION_HEADINGS = frozenset(
    {
        "education",
        "skills",
        "technical skills",
        "projects",
        "research projects",
        "experience",
        "work experience",
        "research experience",
        "professional experience",
        "publications",
        "certifications",
        "languages",
        "awards",
        "interests",
        "summary",
        "professional summary",
        "volunteer experience",
    }
)


_HEADER_FIELDS = frozenset(
    {
        "name",
        "email",
        "phone",
        "address",
        "website",
        "linkedin",
        "github",
    }
)


@dataclass(frozen=True)
class _Section:
    """Original positions of a complete CV section."""

    heading: str

    start: int

    end: int

    body_start: int


def _normalize_heading(value: str) -> str:
    """Normalize heading labels without changing source text."""

    return " ".join(value.strip().removesuffix(":").casefold().split())


def _blocks(
    cv_text: str,
) -> list[tuple[int, int]]:
    """Locate nonempty blocks separated by blank lines.

    Block boundaries exclude trailing line separators.
    Separators are preserved independently during reordering.
    """

    blocks: list[tuple[int, int]] = []

    offset = 0

    start: int | None = None

    end = 0

    for raw_line in cv_text.splitlines(keepends=True):
        line = raw_line.rstrip("\r\n")

        if line.strip():
            if start is None:
                start = offset

            end = offset + len(line)

        elif start is not None:
            blocks.append((start, end))

            start = None

        offset += len(raw_line)

    if start is not None:
        blocks.append((start, end))

    return blocks


def _is_header(block: str) -> bool:
    """Recognize explicitly labelled identifying information."""

    lines = block.splitlines()

    if not lines:
        return False

    for line in lines:
        label, separator, value = line.partition(":")

        if not separator:
            return False

        if _normalize_heading(label) not in _HEADER_FIELDS:
            return False

        if not value.strip():
            return False

    return True


def _parse_sections(
    cv_text: str,
) -> list[_Section]:
    """Identify sections using conservative layout rules."""

    sections: list[_Section] = []

    seen: set[str] = set()

    for index, (start, end) in enumerate(
        _blocks(cv_text),
    ):
        block = cv_text[start:end]

        lines = block.splitlines(keepends=True)

        heading = _normalize_heading(lines[0])

        if heading not in _SECTION_HEADINGS:
            if index == 0 and _is_header(block):
                continue

            raise ValueError("Unrecognized or ambiguous CV section.")

        if heading in seen:
            raise ValueError("Duplicate CV section heading.")

        if len(lines) < 2:
            raise ValueError("CV section has no content.")

        # A second recognized heading inside the same block
        # indicates missing or ambiguous section boundaries.
        if any(_normalize_heading(line) in _SECTION_HEADINGS for line in lines[1:]):
            raise ValueError("Ambiguous CV section boundaries.")

        seen.add(heading)

        sections.append(
            _Section(
                heading=heading,
                start=start,
                end=end,
                body_start=start + len(lines[0]),
            )
        )

    if not sections:
        raise ValueError("No recognized CV sections.")

    return sections


def _validated_sections(cv_text: str) -> list[_Section]:
    """Validate line endings and parse the complete CV layout."""

    # Support LF and CRLF. Reject unusual line separators
    # rather than calculate ambiguous source positions.
    if any(character in cv_text for character in "\v\f\x1c\x1d\x1e\x85\u2028\u2029"):
        raise ValueError("Unsupported CV line separator.")

    if "\r" in cv_text.replace("\r\n", ""):
        raise ValueError("Unsupported CV line ending.")

    return _parse_sections(cv_text)


def reorderable_source_spans(
    cv_text: str,
    source_spans: Iterable[tuple[int, int]],
) -> set[tuple[int, int]]:
    """Find eligible source spans using one complete section parse.

    Only spans from a non-first complete section permit a nontrivial
    reorder. Invalid or ambiguous documents permit no reordering.
    """

    try:
        sections = _validated_sections(cv_text)
    except ValueError:
        return set()

    return {
        (start, end)
        for start, end in source_spans
        if 0 <= start < end <= len(cv_text)
        and cv_text[start:end].strip()
        and any(section.body_start <= start < end <= section.end for section in sections[1:])
    }


def reorder_section_ranges(
    cv_text: str,
    source_span: tuple[int, int],
) -> list[tuple[int, int]]:
    """Return original source ranges in the adapted section order.

    The original header, section content, whitespace separators
    and trailing line endings are preserved.

    Original source coordinates remain valid after reordering,
    allowing other accepted operations to reference their
    original evidence positions.

    This is a local editing primitive. The caller must verify
    evidence provenance, authorization and suggestion acceptance.
    """

    if not isinstance(source_span, tuple):
        raise ValueError("Invalid evidence source span.")

    if len(source_span) != 2:
        raise ValueError("Invalid evidence source span.")

    start, end = source_span

    if type(start) is not int or type(end) is not int:
        raise ValueError("Invalid evidence source span.")

    if not 0 <= start < end <= len(cv_text):
        raise ValueError("Invalid evidence source span.")

    if not cv_text[start:end].strip():
        raise ValueError("Evidence source span is empty.")

    sections = _validated_sections(cv_text)

    selected_index: int | None = None

    for index, section in enumerate(sections):
        if section.body_start <= start < end <= section.end:
            selected_index = index

            break

    if selected_index is None:
        raise ValueError("Evidence does not belong to one complete CV section.")

    if selected_index == 0:
        return [(0, len(cv_text))]

    # Preserve the original header and trailing text.
    prefix = (0, sections[0].start)

    suffix = (
        sections[-1].end,
        len(cv_text),
    )

    # Preserve the original separators independently of
    # section contents, including CRLF and blank-line spaces.
    separators = [
        (current.end, following.start)
        for current, following in zip(
            sections,
            sections[1:],
            strict=False,
        )
    ]

    section_ranges = [(section.start, section.end) for section in sections]

    selected = section_ranges.pop(selected_index)

    section_ranges.insert(0, selected)

    ranges = [prefix]

    for index, section_range in enumerate(section_ranges):
        ranges.append(section_range)

        if index < len(separators):
            ranges.append(separators[index])

    ranges.append(suffix)

    return [(start, end) for start, end in ranges if start < end]


def reorder_section(
    cv_text: str,
    source_span: tuple[int, int],
) -> str:
    """Move a complete section while preserving its source text."""

    ranges = reorder_section_ranges(
        cv_text,
        source_span,
    )

    return "".join(cv_text[start:end] for start, end in ranges)
