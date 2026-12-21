"""Conservative CV qualification context (FR-22, NFR-23).

Explicit labels establish evidence only within supported source contexts.
Unknown or nonaffirmative contexts fail closed rather than being treated
as the student's own qualifications.
"""

import re
import unicodedata
from collections.abc import Iterator

_QUALIFICATION_LABELS = frozenset(
    {
        "skill",
        "skills",
        "learning",
        "degree",
        "field",
        "language",
        "grade",
    }
)

_QUALIFICATION_HEADINGS = frozenset(
    {
        "education",
        "skills",
        "technical skills",
        "languages",
    }
)

_OWNER_HEADINGS = frozenset(
    {
        "my qualifications",
        "my own qualifications",
        "my skills",
        "my education",
        "my language skills",
        "kişisel niteliklerim",
        "becerilerim",
        "eğitim bilgilerim",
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

_NEGATION = re.compile(
    r"\b(?:"
    r"no|not|never|without|none|neither|nor|"
    r"lack|lacks|lacking|missing|unfamiliar|"
    r"cannot|can't|don't|doesn't|haven't|"
    r"hasn't|unable|"
    r"yok|değil|değilim|bilmiyorum|"
    r"olmadığım|olmadığını|eksik"
    r")\b"
)

_ASPIRATION = re.compile(
    r"\b(?:"
    r"planning to|plan to|want to|hope to|"
    r"would like to|aim to|intend to|"
    r"currently learning|"
    r"interested in|future goal|"
    r"öğrenmek|öğreniyorum|hedefim"
    r")\b"
)

_NONAFFIRMATIVE_SCOPE = re.compile(
    r"\b(?:"
    r"requirements?|job posting|job advertisement|"
    r"job description|job advert|vacancy|"
    r"example|sample cv|template|fictional|"
    r"third[- ]party|another person|"
    r"other candidates?|other students?|"
    r"team member|colleague|"
    r"learning goals?|learning objectives?|"
    r"desired qualifications?|"
    r"expected qualifications?|"
    r"future qualifications?|"
    r"gereksinimler?|gereksinimleri|"
    r"iş ilanı|örnek|başka aday"
    r")\b"
)

_AMBIGUOUS_VALUE = re.compile(
    r"\b(?:"
    r"job requirements?|target requirements?|"
    r"example|third[- ]party|"
    r"required qualifications?|"
    r"desired qualifications?|"
    r"learning goals?"
    r")\b"
)

# A qualification term beginning with "learning" (or explicitly annotated
# as learning) is aspirational. Technical terms such as Machine Learning
# and Deep Learning are not.
_LEARNING_INTENT = re.compile(r"(?:^|[,;(\[]| -)\s*learning\b")

# A retrospective disclaimer may refer to evidence in an earlier block.
# Clear previously collected evidence when its scope cannot be isolated.
_RETROSPECTIVE_REFERENCE = re.compile(
    r"\b(?:these|those|above|preceding|previous|listed|foregoing)\b"
    r"|^(?:not my qualifications|not mine)\b"
)


# Explicit retrospective ownership denials may invalidate evidence
# across blank lines. Anchor these statements to avoid interpreting
# prospective job-requirement headings as retrospective disclaimers.
_OWNERSHIP_DENIAL = re.compile(
    r"^(?:not my (?:own )?"
    r"(?:qualifications?|skills?|experience|education|credentials)"
    r"|not mine)\b"
    r"|^(?:(?:the|these|those|above|listed|previous) )*"
    r"(?:qualifications?|skills?|experience|education|credentials)"
    r"(?: (?:listed|above))? "
    r"(?:are not (?:mine|my own)|is not (?:mine|my own)"
    r"|(?:belong|belongs) to "
    r"(?:someone else|another person|"
    r"(?:my|a|the) (?:colleague|friend|classmate|teammate)))\b"
    r"|^(?:(?:bu )?"
    r"(?:beceriler(?:im)?|nitelikler(?:im)?|yetkinlikler(?:im)?) )?"
    r"bana ait de[\u011fg]il\b"
)


SourceLine = tuple[str, tuple[int, int]]


def _normalize(value: str) -> str:
    """Normalize context for comparison without changing source positions."""

    normalized = unicodedata.normalize(
        "NFKC",
        value,
    ).casefold()

    normalized = (
        normalized.replace("\u0307", "")
        .replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u2011", "-")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
    )

    return " ".join(normalized.split())


def _heading(value: str) -> str:
    return _normalize(value).removesuffix(":").strip()


def _blocks(cv_text: str) -> Iterator[list[SourceLine]]:
    """Yield nonempty source blocks with their original line positions."""

    block: list[SourceLine] = []

    offset = 0

    for raw_line in cv_text.splitlines(keepends=True):
        lines = raw_line.splitlines()
        line = lines[0] if lines else ""

        span = (
            offset,
            offset + len(line),
        )

        offset += len(raw_line)

        if line.strip():
            block.append((line, span))

        elif block:
            yield block
            block = []

    if block:
        yield block


def qualification_lines(
    cv_text: str,
) -> tuple[list[SourceLine], bool]:
    """Return supported qualification lines and reordering eligibility.

    Standalone explicit labels and known qualification headings are
    accepted. Unrecognized contexts block further evidence until a
    separate, explicitly owner-attributed qualification section.

    Blank lines and ordinary qualification headings alone cannot reset
    an ambiguous or nonaffirmative scope.

    Negated or aspirational qualification lists are rejected as a
    whole because individual comma-separated terms may share scope.

    Explicit retrospective ownership denials invalidate previously
    collected evidence even across separate blocks. A prospective
    job-requirement heading is not itself a retrospective denial.

    Reordering is disabled for ambiguous documents to avoid changing
    the relationship between qualifications and surrounding context.
    """

    supported: list[SourceLine] = []

    blocked = False
    reorder_safe = True

    # The document's opening lines (name, one-line headline) precede every
    # label and heading; plain lines there are identity, not a context.
    leading = True

    for block in _blocks(cv_text):
        block_supported: list[SourceLine] = []

        first_heading = _heading(block[0][0])

        if first_heading in _OWNER_HEADINGS:
            blocked = False

            # The existing reorder primitive does not recognize
            # these additional owner-attribution headings.
            reorder_safe = False

        for index, (line, span) in enumerate(block):
            heading = _heading(line)

            if index == 0 and heading in _OWNER_HEADINGS:
                continue

            if _OWNERSHIP_DENIAL.search(heading):
                # Ownership is explicitly denied, and its precise scope
                # cannot be established safely. Invalidate prior support.
                supported.clear()
                block_supported.clear()
                blocked = True
                reorder_safe = False
                continue

            label, separator, value = line.partition(":")

            label = _normalize(label)

            if separator or heading in _QUALIFICATION_HEADINGS:
                leading = False

            if separator and label in _HEADER_FIELDS:
                continue

            if separator and label in _QUALIFICATION_LABELS and value.strip():
                normalized_value = _normalize(value)

                if (
                    _NEGATION.search(normalized_value)
                    or _ASPIRATION.search(normalized_value)
                    or _LEARNING_INTENT.search(normalized_value)
                    or _AMBIGUOUS_VALUE.search(normalized_value)
                    or ":" in normalized_value
                ):
                    block_supported.clear()
                    blocked = True
                    reorder_safe = False
                    continue

                if not blocked:
                    block_supported.append((line, span))

                continue

            if (
                _NEGATION.search(heading)
                or _ASPIRATION.search(heading)
                or _NONAFFIRMATIVE_SCOPE.search(heading)
            ):
                # A retrospective disclaimer may invalidate evidence
                # across a blank line, not just within the current block.
                if _RETROSPECTIVE_REFERENCE.search(heading):
                    supported.clear()
                block_supported.clear()
                blocked = True
                reorder_safe = False
                continue

            if heading in _QUALIFICATION_HEADINGS:
                continue

            if leading and not separator:
                reorder_safe = False
                continue

            # Unknown prose or headings are not evidence of the
            # student's own qualifications. Do not infer ownership.
            blocked = True
            reorder_safe = False

        supported.extend(block_supported)

    return supported, reorder_safe
