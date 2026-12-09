"""Independent CV evidence extraction (FR-22, NFR-23).

Conservative extraction from explicitly labelled CV content.
Evidence is established locally, independently of LLM responses.
"""

import math
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from hashlib import sha256

from app.cv_adaptor.models import SuggestionKind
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


@dataclass(frozen=True)
class EvidenceBundle:
    """Locally established evidence and permitted suggestions."""

    requirement_support: dict[
        str,
        dict[str, EvidenceStrength],
    ]

    suggestion_permissions: dict[
        str,
        set[SuggestionKind],
    ]

    excerpts: dict[str, str]

    source_spans: dict[str, tuple[int, int]]

    source_digest: str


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


def _candidates(cv_text: str) -> Iterator[_Candidate]:
    """Extract explicitly labelled qualifications.

    Unrecognized and unstructured lines are ignored.
    """

    for line in cv_text.splitlines():
        label, separator, value = line.partition(":")

        if not separator:
            continue

        label = _normalize(label)
        value = value.strip()

        if not value:
            continue

        if label in {"skills", "skill", "learning"}:
            learning = label == "learning"

            for term in value.split(","):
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
    cv_text: str,
) -> Iterator[tuple[_Candidate, tuple[int, int]]]:
    """Extract candidates while retaining original line positions."""

    offset = 0

    for raw_line in cv_text.splitlines(keepends=True):
        lines = raw_line.splitlines()
        line = lines[0] if lines else ""

        span = (
            offset,
            offset + len(line),
        )

        offset += len(raw_line)

        for candidate in _candidates(line):
            yield candidate, span


def _strength(
    requirement: Requirement,
    candidate: _Candidate,
) -> EvidenceStrength | None:
    """Compare one extracted qualification with a requirement."""

    if requirement.rule_type != candidate.rule_type:
        return None

    # Require exact normalized skill names rather than broad
    # word matching. This prevents Java/JavaScript confusion.
    if requirement.rule_type == "skill":
        required = requirement.threshold.get("skill")

        if not isinstance(required, str):
            return None

        actual = candidate.profile.skills[0]

        if _normalize(actual) != _normalize(required):
            return None

    # Also use conservative exact matching for field names.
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

    # A lower documented qualification provides partial
    # evidence, but does not satisfy the eligibility rule.
    if result.reason in {
        "degree_too_low",
        "language_too_low",
        "grade_too_low",
    }:
        return "partly_met"

    return None


def build_evidence(
    cv_text: str,
    requirements: Sequence[Requirement],
) -> EvidenceBundle:
    """Build deterministic, requirement-specific CV evidence.

    Only relevant evidence is returned. Suggestion permissions
    remain conservative until concrete editing operations exist.
    Source positions and a digest bind evidence to the original
    extracted CV text.
    """

    requirement_ids = [requirement.id for requirement in requirements]

    if len(requirement_ids) != len(set(requirement_ids)):
        raise ValueError("Duplicate requirement identifiers.")

    requirement_support: dict[
        str,
        dict[str, EvidenceStrength],
    ] = {requirement.id: {} for requirement in requirements}

    suggestion_permissions: dict[
        str,
        set[SuggestionKind],
    ] = {}

    excerpts: dict[str, str] = {}

    source_spans: dict[str, tuple[int, int]] = {}

    for index, (candidate, span) in enumerate(
        _positioned_candidates(cv_text),
        start=1,
    ):
        evidence_id = f"ev-{index}"

        for requirement in requirements:
            strength = _strength(
                requirement,
                candidate,
            )

            if strength is None:
                continue

            requirement_support[requirement.id][evidence_id] = strength

            excerpts[evidence_id] = candidate.excerpt

            source_spans[evidence_id] = span

            # Highlight existing information without changing
            # its meaning or inventing additional experience.
            suggestion_permissions[evidence_id] = {
                "highlight",
            }

    return EvidenceBundle(
        requirement_support=requirement_support,
        suggestion_permissions=suggestion_permissions,
        excerpts=excerpts,
        source_spans=source_spans,
        source_digest=sha256(
            cv_text.encode("utf-8"),
        ).hexdigest(),
    )
