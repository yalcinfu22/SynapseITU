"""Independent CV evidence extraction (FR-22, NFR-23).

Conservative extraction from explicitly labelled CV content.
Evidence is established locally, independently of LLM responses.
"""

import math
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from hashlib import sha256

from app.cv_adaptor.context import qualification_lines, skill_list_items
from app.cv_adaptor.limits import (
    MAX_CANDIDATES,
    MAX_EVIDENCE_ASSOCIATIONS,
    MAX_EVIDENCE_ITEMS,
    validate_input_limits,
)
from app.cv_adaptor.models import SuggestionKind
from app.cv_adaptor.operations import reorderable_source_spans
from app.cv_adaptor.security import requirements_digest, validate_requirements
from app.cv_adaptor.validation import EvidenceStrength
from app.eligibility.models import (
    CEFR_LEVELS,
    DEGREE_LEVELS,
    Education,
    Language,
    Profile,
    Requirement,
    RuleType,
)
from app.eligibility.rules import Status, check

_KEYWORD_EQUIVALENTS = {
    "sql": "Structured Query Language",
    "structured query language": "SQL",
    "html": "Hypertext Markup Language",
    "hypertext markup language": "HTML",
    "css": "Cascading Style Sheets",
    "cascading style sheets": "CSS",
}


_DEGREE_REWORDINGS = {
    "bachelor_student": "Bachelor's degree (in progress)",
    "bachelor": "Bachelor's degree",
    "master": "Master's degree",
}


_LANGUAGE_NAMES = {
    "en": "English",
    "tr": "Turkish",
}


@dataclass(frozen=True)
class EvidenceBundle:
    """Locally established evidence and permitted suggestions."""

    requirement_support: dict[str, dict[str, EvidenceStrength]]

    suggestion_permissions: dict[str, set[SuggestionKind]]

    excerpts: dict[str, str]

    source_spans: dict[str, tuple[int, int]]

    highlight_spans: dict[str, tuple[int, int]]

    skills_per_line: dict[tuple[int, int], int]

    source_digest: str

    requirements_digest: str

    keyword_additions: dict[str, str]

    rewordings: dict[str, str]


@dataclass(frozen=True)
class _Candidate:
    """One explicitly labelled qualification."""

    rule_type: RuleType

    excerpt: str

    profile: Profile

    learning: bool = False


def _normalize(value: str) -> str:
    return " ".join(value.casefold().split())


def _profile(**fields) -> Profile:
    """Build an isolated profile containing only one qualification."""

    return Profile(
        student_id="cv-evidence",
        **fields,
    )


def _equivalent_keyword(
    actual: str,
    required: str,
) -> str | None:
    """Return a registered equivalent matching the requirement."""

    equivalent = _KEYWORD_EQUIVALENTS.get(
        _normalize(actual),
    )

    if equivalent is None:
        return None

    if _normalize(equivalent) != _normalize(required):
        return None

    return equivalent


def _keyword_exists(
    normalized_cv: str,
    keyword: str,
) -> bool:
    """Detect an existing keyword without substring matching."""

    pattern = r"(?<!\w)" + re.escape(_normalize(keyword)) + r"(?!\w)"

    return re.search(pattern, normalized_cv) is not None


def _candidates(cv_text: str, skill_list: bool = False) -> Iterator[_Candidate]:
    """Extract explicitly labelled qualifications. With ``skill_list``, the line is a list of
    skills under a sub-label of a skills section ("Frontend: React, TypeScript")."""

    for line in cv_text.splitlines():
        label, separator, value = line.partition(":")

        if skill_list and not separator:
            # A plain list line of a skills section: the whole line is the list.
            label, value = "", line
        elif not separator:
            continue

        label = _normalize(label)
        value = value.strip()

        if not value:
            continue

        if skill_list or label in {"skills", "skill", "learning"}:
            learning = label == "learning"

            terms = skill_list_items(value) if skill_list else value.split(",")

            for term in terms:
                term = term.strip()

                if not term:
                    continue

                prefix = "Learning" if learning else "Skills"

                yield _Candidate(
                    rule_type="skill",
                    excerpt=f"{prefix}: {term}",
                    profile=_profile(skills=[term]),
                    learning=learning,
                )

        elif label == "degree":
            level = _normalize(value)

            if level not in DEGREE_LEVELS:
                continue

            yield _Candidate(
                rule_type="degree_level",
                excerpt=f"Degree: {value}",
                profile=_profile(
                    education=[
                        Education(degree_level=level),
                    ],
                ),
            )

        elif label == "field":
            yield _Candidate(
                rule_type="field_of_study",
                excerpt=f"Field: {value}",
                profile=_profile(
                    education=[
                        Education(field=value),
                    ],
                ),
            )

        elif label == "language":
            match = re.fullmatch(
                r"([A-Za-z]{2,3})\s+([ABCabc][12])",
                value,
            )

            if match is None:
                continue

            code, level = match.groups()
            level = level.upper()

            if level not in CEFR_LEVELS:
                continue

            yield _Candidate(
                rule_type="language",
                excerpt=f"Language: {value}",
                profile=_profile(
                    languages=[
                        Language(
                            code=code.lower(),
                            level=level,
                        ),
                    ],
                ),
            )

        elif label == "grade":
            match = re.fullmatch(
                r"([0-9]+(?:\.[0-9]+)?)\s*/\s*"
                r"([0-9]+(?:\.[0-9]+)?)",
                value,
            )

            if match is None:
                continue

            grade, scale = map(float, match.groups())

            if not math.isfinite(grade):
                continue

            if not math.isfinite(scale):
                continue

            if scale <= 0 or not 0 <= grade <= scale:
                continue

            yield _Candidate(
                rule_type="grade",
                excerpt=f"Grade: {value}",
                profile=_profile(
                    education=[
                        Education(
                            grade=grade,
                            grade_scale=scale,
                        ),
                    ],
                ),
            )


def _positioned_candidates(
    lines: Sequence[tuple[str, tuple[int, int]]],
    skill_lists: frozenset[tuple[int, int]] = frozenset(),
) -> Iterator[tuple[_Candidate, tuple[int, int]]]:
    """Extract candidates from context-approved original source lines."""

    for line, span in lines:
        for candidate in _candidates(line, skill_list=span in skill_lists):
            yield candidate, span


def _strength(
    requirement: Requirement,
    candidate: _Candidate,
) -> EvidenceStrength | None:
    """Compare one extracted qualification with a requirement."""

    if requirement.rule_type != candidate.rule_type:
        return None

    if requirement.rule_type == "skill":
        required = requirement.threshold.get("skill")

        if not isinstance(required, str):
            return None

        actual = candidate.profile.skills[0]

        if _normalize(actual) != _normalize(required):
            equivalent = _equivalent_keyword(
                actual,
                required,
            )

            if equivalent is None:
                return None

            # CV Adaptor terminology equivalence does not
            # modify the shared eligibility engine.
            if candidate.learning:
                return "partly_met"

            return "met"

    if requirement.rule_type == "field_of_study":
        allowed = requirement.threshold.get("fields")

        if not isinstance(allowed, list):
            return None

        actual = candidate.profile.education[0].field

        if actual is None:
            return None

        if not any(
            isinstance(field, str) and _normalize(field) == _normalize(actual) for field in allowed
        ):
            return None

    result = check(
        requirement,
        candidate.profile,
    )

    if result.status == Status.MET:
        if candidate.learning:
            return "partly_met"

        return "met"

    if result.reason in {
        "degree_too_low",
        "language_too_low",
        "grade_too_low",
    }:
        return "partly_met"

    return None


def _authorized_keyword(
    candidate: _Candidate,
    requirement: Requirement,
    source_line: str,
    normalized_cv: str,
) -> str | None:
    """Authorize only relevant, registered keyword additions."""

    if candidate.rule_type != "skill":
        return None

    if requirement.rule_type != "skill":
        return None

    if candidate.learning:
        return None

    required = requirement.threshold.get("skill")

    if not isinstance(required, str):
        return None

    actual = candidate.profile.skills[0]

    if _normalize(actual) == _normalize(required):
        return None

    keyword = _equivalent_keyword(
        actual,
        required,
    )

    if keyword is None:
        return None

    label, separator, value = source_line.partition(":")

    if not separator:
        return None

    if _normalize(label) not in {"skills", "skill"}:
        return None

    if "," in value:
        return None

    if _normalize(value) != _normalize(actual):
        return None

    if _keyword_exists(normalized_cv, keyword):
        return None

    return keyword


def _authorized_rewording(
    candidate: _Candidate,
    source_line: str,
) -> str | None:
    """Return a controlled, meaning-preserving replacement.

    Only explicitly registered degree and language
    transformations are authorized.

    The replacement preserves qualification status and
    proficiency level, including partial qualifications.
    """

    label, separator, value = source_line.partition(":")

    if not separator:
        return None

    label = _normalize(label)
    value = value.strip()

    replacement: str

    if candidate.rule_type == "degree_level" and label == "degree":
        degree = _DEGREE_REWORDINGS.get(
            _normalize(value),
        )

        if degree is None:
            return None

        replacement = f"Degree: {degree}"

    elif candidate.rule_type == "language" and label == "language":
        match = re.fullmatch(
            r"([A-Za-z]{2,3})\s+([ABCabc][12])",
            value,
        )

        if match is None:
            return None

        code, level = match.groups()

        name = _LANGUAGE_NAMES.get(
            code.lower(),
        )

        if name is None:
            return None

        level = level.upper()

        if level not in CEFR_LEVELS:
            return None

        replacement = f"Language: {name} (CEFR {level})"

    else:
        return None

    # Preserve original surrounding whitespace.
    leading = source_line[: len(source_line) - len(source_line.lstrip())]

    trailing = source_line[len(source_line.rstrip()) :]

    replacement = leading + replacement + trailing

    if replacement == source_line:
        return None

    return replacement


def build_evidence(
    cv_text: str,
    requirements: Sequence[Requirement],
) -> EvidenceBundle:
    """Build deterministic, requirement-specific CV evidence.

    All editing permissions and replacement text are
    independently established before invoking the LLM.
    """

    validate_input_limits(cv_text, requirements)
    validate_requirements(requirements)

    requirement_ids = [requirement.id for requirement in requirements]

    if len(requirement_ids) != len(set(requirement_ids)):
        raise ValueError("Duplicate requirement identifiers.")

    requirement_support: dict[str, dict[str, EvidenceStrength]] = {
        requirement.id: {} for requirement in requirements
    }

    suggestion_permissions: dict[str, set[SuggestionKind]] = {}

    excerpts: dict[str, str] = {}

    source_spans: dict[str, tuple[int, int]] = {}

    highlight_spans: dict[str, tuple[int, int]] = {}
    skills_per_line: dict[tuple[int, int], int] = {}
    skill_cursor = 0

    keyword_additions: dict[str, str] = {}

    rewordings: dict[str, str] = {}

    normalized_cv = _normalize(cv_text)

    lines, reorder_safe, skill_lists = qualification_lines(cv_text)

    authorized_keywords: set[str] = set()

    association_count = 0

    for index, (candidate, span) in enumerate(
        _positioned_candidates(lines, skill_lists),
        start=1,
    ):
        if index > MAX_CANDIDATES:
            raise ValueError("Too many CV qualification candidates.")

        evidence_id = f"ev-{index}"

        start, end = span

        source_line = cv_text[start:end]

        # Count all parsed skills, including ones without a matching requirement.
        # Locate repeated terms in source order without assuming a list separator.
        highlight = span
        if candidate.rule_type == "skill":
            if span not in skills_per_line:
                skills_per_line[span] = 0
                skill_cursor = start + source_line.find(":") + 1
            skills_per_line[span] += 1
            term = candidate.profile.skills[0]
            term_start = cv_text.index(term, skill_cursor, end)
            skill_cursor = term_start + len(term)
            highlight = (term_start, skill_cursor)

        for requirement in requirements:
            strength = _strength(
                requirement,
                candidate,
            )

            if strength is None:
                continue

            if evidence_id not in excerpts and len(excerpts) >= MAX_EVIDENCE_ITEMS:
                raise ValueError("Too many CV evidence items.")

            association_count += 1

            if association_count > MAX_EVIDENCE_ASSOCIATIONS:
                raise ValueError("Too many requirement evidence associations.")

            requirement_support[requirement.id][evidence_id] = strength

            excerpts[evidence_id] = candidate.excerpt

            source_spans[evidence_id] = span
            highlight_spans[evidence_id] = highlight

            if evidence_id not in suggestion_permissions:
                permissions: set[SuggestionKind] = {
                    "highlight",
                }

                replacement = _authorized_rewording(
                    candidate,
                    source_line,
                )

                if replacement is not None:
                    rewordings[evidence_id] = replacement

                    permissions.add("reword")

                suggestion_permissions[evidence_id] = permissions

            # Partial qualifications may be reworded,
            # but cannot authorize new skill keywords.
            if strength != "met":
                continue

            keyword = _authorized_keyword(
                candidate,
                requirement,
                source_line,
                normalized_cv,
            )

            if keyword is None:
                continue

            normalized_keyword = _normalize(keyword)

            if normalized_keyword in authorized_keywords:
                continue

            keyword_additions[evidence_id] = keyword

            authorized_keywords.add(normalized_keyword)

            suggestion_permissions[evidence_id].add(
                "add_keyword",
            )

    # Parse the document at most once, after collecting supported spans.
    if reorder_safe and source_spans:
        reorderable = reorderable_source_spans(cv_text, source_spans.values())

        for evidence_id, span in source_spans.items():
            if span in reorderable:
                suggestion_permissions[evidence_id].add("reorder_section")

    return EvidenceBundle(
        requirement_support=requirement_support,
        suggestion_permissions=suggestion_permissions,
        excerpts=excerpts,
        source_spans=source_spans,
        highlight_spans=highlight_spans,
        skills_per_line=skills_per_line,
        source_digest=sha256(
            cv_text.encode("utf-8"),
        ).hexdigest(),
        requirements_digest=requirements_digest(
            requirements,
        ),
        keyword_additions=keyword_additions,
        rewordings=rewordings,
    )
