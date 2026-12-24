"""Conservative CV qualification context (FR-22, NFR-23).

Explicit labels establish evidence only within supported source contexts.
Unknown or nonaffirmative contexts fail closed rather than being treated
as the student's own qualifications.
"""

import re
import unicodedata
from collections.abc import Iterator

from app.catalogue import find
from app.profiles.cv_summary_evidence import (
    denies_ownership,
    has_doubt,
    heading_section,
    names_another_person,
    tag_texts,
    with_heading_form,
)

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

_SUB_LABEL = re.compile(r"[^\W\d_][\w &/+.#-]*")

# The items of a list line of a skills section, and a bullet before the line.
_LIST_BREAK = re.compile(r"[,;|•·]")
_BULLET = re.compile(r"^\s*(?:[-*•·▪○‣–—]+|\d{1,2}[.)])\s+")
_VERSION = re.compile(r"\s+v?\d+(?:\.\d+)*\+?$")

# An e-mail address or a link says nothing about the scope: "example" in "a@example.com".
_ADDRESS = re.compile(r"\S+@\S+|\b(?:https?://|www\.)\S+", re.IGNORECASE)


def _table_row(line: str) -> tuple[str, int] | None:
    """The section of a table row ("SKILLS Python, Java") and where its text starts."""

    if _BULLET.match(line) or heading_section(line) is not None:
        return None

    text = line.strip()
    form = with_heading_form(text, has_doubt(text))
    label, separator, values = form.partition(": ")

    if form == text or not separator:
        return None

    section = heading_section(label)
    start = line.find(values.split()[0], line.index(text) + len(label))

    return None if section is None else (section, start)


def skill_list_items(text: str) -> list[str]:
    """The items of a list of skills: separated by commas, semicolons, bars or bullets, or
    skills of the catalogue with only spaces between them."""

    if tags := tag_texts("skill", _BULLET.sub("", text)):
        return tags

    items = (
        item.strip().removesuffix(".").strip() for item in _LIST_BREAK.split(_BULLET.sub("", text))
    )
    return [item for item in items if item]


def _plain_list(line: str) -> bool:
    """A plain line of a skills section that is a list, not a sentence: each item has at most
    four words, and at least one item is a skill of the catalogue. A line of skills with only
    spaces between them is a list too."""

    if tag_texts("skill", _BULLET.sub("", line)):
        return True

    items = [item.strip() for item in _LIST_BREAK.split(_BULLET.sub("", line).strip())]

    if any(not item or len(item.removesuffix(".").split()) > 4 for item in items):
        return False

    return any(
        find("skill", _VERSION.sub("", item.removesuffix(".").strip())) is not None
        for item in items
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


_EXPERIENCE_HEADINGS = frozenset(
    {"experience", "work experience", "professional experience", "deneyim", "iş deneyimi"}
)

# Require a complete action, not just a bullet or an occurrence of "colleague".
# Do not consume a trailing qualification label or an unfinished lead-in to a list.
_EXPERIENCE_ACTION = re.compile(
    r"(?:(?:i|we) )?(?:"
    r"did not (?:need|require) an? (?!skill|qualification|credential|requirement)[\w-]+|"
    r"(?:worked|collaborated|paired) with (?:a|my|another) colleague|"
    r"(?:worked|(?:built|developed|delivered) an? [\w-]+) "
    r"without (?:supervision|assistance|dependencies|downtime)"
    r")"
)


def _is_experience(heading: str) -> bool:
    return _heading(heading).strip(" -_=*#|") in _EXPERIENCE_HEADINGS


def _declares_scope(line: str, *, in_experience: bool) -> bool:
    """A heading-like line: it ends with a colon, or it is short with no comma and no full
    stop. A non-affirmative heading ("Target job requirements") declares the scope of what
    follows; a sentence with a doubt ("... did not meet the requirements.") does not."""

    text = line.strip()

    if text.endswith(":"):
        return True

    if in_experience and _EXPERIENCE_ACTION.fullmatch(_normalize(_BULLET.sub("", text))):
        return False

    return "," not in text and not text.endswith((".", "!", "?")) and len(text.split()) <= 6


def _sub_label(label: str) -> bool:
    """A short sub-label of a skills section ("Backend & AI", "Data & tools")."""

    return 0 < len(label.split()) <= 4 and _SUB_LABEL.fullmatch(label) is not None


def qualification_lines(
    cv_text: str,
) -> tuple[list[SourceLine], bool, frozenset[tuple[int, int]]]:
    """Return supported qualification lines, reordering eligibility, and the source spans of
    the lines that are skill lists under a sub-label.

    Standalone explicit labels and known qualification headings are
    accepted. Under a skills heading, a line with a short sub-label
    ("Frontend: React, TypeScript") and a plain list line ("Python, Java,
    SQL", "Docker | Git", "Python Java") are lists of skills. A row of a
    table ("SKILLS Python, Java") is a section heading and its text; the
    line of its skills starts after the heading.

    A known section heading starts a new section. The text of a PDF CV
    has no blank lines, so its headings are the only boundaries.
    Unrecognized prose, and a sentence with a doubt, block the rest of
    their own section only; a doubt also takes away the evidence of its
    section, because the items of a section may share its scope.

    A heading-like line with a nonaffirmative scope ("Target job
    requirements", "Colleague:") and an explicit ownership denial ("The
    following skills are not mine.") block all later evidence until a
    separate, explicitly owner-attributed section. Section headings
    alone cannot reset such a scope. In a skills section, such a heading
    with a colon keeps the skills before it.

    Negated or aspirational qualification lists are rejected as a
    whole because individual comma-separated terms may share scope.

    Explicit retrospective ownership denials invalidate previously
    collected evidence even across sections. A prospective
    job-requirement heading is not itself a retrospective denial.

    Reordering is disabled for ambiguous documents to avoid changing
    the relationship between qualifications and surrounding context.
    """

    supported: list[SourceLine] = []
    section: list[SourceLine] = []
    skill_lists: set[tuple[int, int]] = set()

    # A declared nonaffirmative scope or an ownership denial: only an
    # owner heading ends it.
    scope_blocked = False

    # Unknown prose or a doubt in this section: the next known section
    # heading ends it.
    section_blocked = False

    skills_section = False
    in_experience = False
    reorder_safe = True

    # The document's opening lines (name, one-line headline) precede every
    # label and heading; plain lines there are identity, not a context.
    leading = True

    for block in _blocks(cv_text):
        # Where the evidence of this block starts in the current section.
        block_start = len(section)

        first_heading = _heading(block[0][0])

        if first_heading in _OWNER_HEADINGS:
            supported.extend(section)
            section = []
            block_start = 0
            scope_blocked = section_blocked = skills_section = False
            in_experience = False

            # The existing reorder primitive does not recognize
            # these additional owner-attribution headings.
            reorder_safe = False

        for index, (line, span) in enumerate(block):
            heading = _heading(line)

            if index == 0 and heading in _OWNER_HEADINGS:
                continue

            following = block[index + 1][0] if index + 1 < len(block) else ""

            if (
                _OWNERSHIP_DENIAL.search(heading)
                # A statement that starts on this line; it can go over a line end of the PDF.
                or (denies_ownership(f"{line}\n{following}") and not denies_ownership(following))
            ):
                # Ownership is explicitly denied, and its precise scope
                # cannot be established safely. Invalidate prior support.
                supported.clear()
                section.clear()
                scope_blocked = True
                reorder_safe = False
                continue

            row = _table_row(line)

            if row is not None:
                # The heading of the row starts a new section; its text is a line of it.
                supported.extend(section)
                section = []
                block_start = 0
                section_blocked = leading = False
                skills_section = row[0] == "Skills"
                in_experience = _is_experience(line[: row[1]])
                line, span = line[row[1] :], (span[0] + row[1], span[1])
                heading = _heading(line)

            label, separator, value = line.partition(":")

            label = _normalize(label)

            # "S K I L L S" is a heading too.
            form = with_heading_form(line.strip(), False)
            opens = None if row else heading_section(form)

            if separator or opens is not None or heading in _QUALIFICATION_HEADINGS:
                leading = False

            if separator and label in _HEADER_FIELDS:
                continue

            skill_list = (
                bool(separator)
                and skills_section
                and opens is None
                and label not in _QUALIFICATION_LABELS
                and _sub_label(label)
            )

            if separator and value.strip() and (label in _QUALIFICATION_LABELS or skill_list):
                normalized_value = _normalize(value)

                if (
                    _NEGATION.search(normalized_value)
                    or _ASPIRATION.search(normalized_value)
                    or _LEARNING_INTENT.search(normalized_value)
                    or _AMBIGUOUS_VALUE.search(normalized_value)
                    or ":" in normalized_value
                    or (
                        skill_list
                        and (
                            _NEGATION.search(label)
                            or _ASPIRATION.search(label)
                            or _NONAFFIRMATIVE_SCOPE.search(label)
                            or names_another_person(line)
                        )
                    )
                ):
                    section.clear()
                    section_blocked = True
                    reorder_safe = False
                    continue

                if not (scope_blocked or section_blocked):
                    section.append((line, span))

                    if skill_list:
                        skill_lists.add(span)

                        # The reorder primitive knows only "Skills:" lines.
                        reorder_safe = False

                continue

            context = _ADDRESS.sub(" ", heading)

            if (
                _NEGATION.search(context)
                or _ASPIRATION.search(context)
                or _NONAFFIRMATIVE_SCOPE.search(context)
                or names_another_person(line)
            ):
                # A retrospective disclaimer may invalidate evidence
                # across sections, not just within the current one.
                retrospective = _RETROSPECTIVE_REFERENCE.search(heading) is not None

                if retrospective:
                    supported.clear()

                if _declares_scope(line, in_experience=in_experience):
                    # A declared scope covers what follows it and its own
                    # block; evidence before a blank line stays. In a skills section,
                    # "Colleague:" is a sub-heading: the skills before it stay.
                    if retrospective or not (skills_section and line.rstrip().endswith(":")):
                        del section[block_start:]

                    scope_blocked = True
                else:
                    section.clear()
                    section_blocked = True

                reorder_safe = False
                continue

            if opens is None and skills_section and not separator and _plain_list(line):
                normalized_line = _normalize(line)

                if _LEARNING_INTENT.search(normalized_line) or _AMBIGUOUS_VALUE.search(
                    normalized_line
                ):
                    section.clear()
                    section_blocked = True
                    reorder_safe = False
                    continue

                if not (scope_blocked or section_blocked):
                    section.append((line, span))
                    skill_lists.add(span)
                    reorder_safe = False

                continue

            if opens is not None or heading in _QUALIFICATION_HEADINGS:
                # A known section heading starts a new section.
                supported.extend(section)
                section = []
                block_start = 0
                section_blocked = False
                skills_section = opens == "Skills"
                in_experience = _is_experience(form)
                continue

            if leading and not separator:
                reorder_safe = False
                continue

            # Unknown prose or headings are not evidence of the
            # student's own qualifications. Do not infer ownership.
            section_blocked = True
            reorder_safe = False

    supported.extend(section)

    return supported, reorder_safe, frozenset(skill_lists)
