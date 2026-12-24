"""Supplementary CV Adaptor security safeguards (NFR-07, NFR-23).

Bind adaptations to their original requirements and reject
detectable contact information before AI dispatch.

These safeguards do not replace production consent,
authorization or comprehensive personal-data protection.
"""

import json
import math
import re
import unicodedata
from collections.abc import Sequence
from hashlib import sha256

from app.eligibility.models import CEFR_LEVELS, DEGREE_LEVELS, Requirement
from app.redaction import remove_contacts


def requirements_digest(
    requirements: Sequence[Requirement],
) -> str:
    """Compute a deterministic digest of the requirement snapshot.

    All requirement fields are included. Dictionary key order
    does not affect the digest, but requirement list order does.

    The digest remains local and is not sent to the AI provider.
    """

    serialized = json.dumps(
        [requirement.model_dump(mode="json") for requirement in requirements],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )

    return sha256(
        serialized.encode("utf-8"),
    ).hexdigest()


_THRESHOLD_KEYS = {
    "skill": {"skill"},
    "degree_level": {"min"},
    "field_of_study": {"fields"},
    "language": {"code", "min"},
    "grade": {"min", "scale"},
}


_PRIVATE_ERROR = "Potential personal data in CV Adaptor prompt."
_INVALID_ERROR = "Invalid CV Adaptor requirement."


def _normalized_contact_text(value: str) -> str:
    """Normalize compatibility characters and remove format characters.

    Inspection only: never change identifiers, evidence or source offsets.
    """

    return "".join(
        character
        for character in unicodedata.normalize("NFKC", value)
        if unicodedata.category(character) != "Cf"
    )


def _reject_contact(value: str) -> None:
    """Reuse the shared best-effort detector without exposing its input."""

    if remove_contacts(value) != value:
        raise ValueError(_PRIVATE_ERROR)


def _check_fragments(fragments: list[str]) -> None:
    """Inspect short adjacent windows, including split email/phone values.

    Examine both concatenated and space-separated forms. Limit windows
    to four values to avoid unbounded combinations or large regex inputs.
    These checks are conservative, not comprehensive DLP.
    """

    for start in range(len(fragments)):
        for end in range(start + 2, min(start + 4, len(fragments)) + 1):
            window = fragments[start:end]
            # Contact patterns require an at-sign, a plus or a zero.
            if not any(
                "@" in fragment or "+" in fragment or "0" in fragment for fragment in window
            ):
                continue
            _reject_contact("".join(window))
            _reject_contact(" ".join(window))


def _check_contact_data(value: object) -> list[str]:
    """Inspect normalized keys and leaves and return ordered string leaves.

    Check adjacent value fragments within each container, including nested
    containers. Keys are inspected independently, not joined with values.
    Callers bound resource usage before invoking this helper.
    """

    if isinstance(value, str):
        normalized = _normalized_contact_text(value)
        _reject_contact(normalized)
        return [normalized]

    fragments: list[str] = []

    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                _reject_contact(_normalized_contact_text(key))
            fragments.extend(_check_contact_data(item))

    elif isinstance(value, list):
        for item in value:
            fragments.extend(_check_contact_data(item))

    _check_fragments(fragments)
    return fragments


def _valid_text(value: object) -> bool:
    """Accept nonempty single-line threshold strings without controls."""

    return (
        isinstance(value, str)
        and bool(_normalized_contact_text(value).strip())
        and not any(
            unicodedata.category(character) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for character in value
        )
    )


def _valid_number(value: object) -> bool:
    # The resource guard already bounds integer sizes and rejects NaN/Inf.
    return type(value) in {int, float} and math.isfinite(value)


def _valid_threshold(requirement: Requirement) -> bool:
    threshold = requirement.threshold
    kind = requirement.rule_type

    if set(threshold) != _THRESHOLD_KEYS.get(kind):
        return False

    if kind == "skill":
        return _valid_text(threshold["skill"])

    if kind == "field_of_study":
        fields = threshold["fields"]
        return (
            isinstance(fields, list)
            and bool(fields)
            and all(_valid_text(field) for field in fields)
        )

    if kind == "degree_level":
        minimum = threshold["min"]
        return _valid_text(minimum) and minimum.strip().lower() in DEGREE_LEVELS

    if kind == "language":
        code = threshold["code"]
        minimum = threshold["min"]
        return (
            _valid_text(code)
            and re.fullmatch(r"[A-Za-z]{2,3}", code.strip()) is not None
            and _valid_text(minimum)
            and minimum.strip().upper() in CEFR_LEVELS
        )

    if kind == "grade":
        minimum = threshold["min"]
        scale = threshold["scale"]
        return (
            _valid_number(minimum) and _valid_number(scale) and scale > 0 and 0 <= minimum <= scale
        )

    return False


def validate_requirements(requirements: Sequence[Requirement]) -> None:
    """Reject invalid or detectably sensitive requirement data locally.

    Call only after validate_input_limits. Inspect the fields that can be
    sent to the provider; local labels and weights stay out of the prompt.
    Type/shape validation does not prove that a value came from an approved
    public catalogue. That provenance is a production integration gate.
    """

    for requirement in requirements:
        _check_contact_data(
            {
                "requirement_id": requirement.id,
                "threshold": requirement.threshold,
            }
        )

        if (
            not _valid_text(requirement.id)
            or requirement.id != requirement.id.strip()
            or not _valid_threshold(requirement)
        ):
            raise ValueError(_INVALID_ERROR)


def validate_prompt_privacy(prompt: str) -> None:
    """Inspect the actual resource-bounded outbound JSON payload.

    Normalization and fragment checking supplement the shared contact
    detector. They cannot identify all names, identifiers or sensitive
    attributes in free-text qualifications. Fail closed on detectable
    contact data without modifying the payload or exposing private values.
    """

    payload = json.loads(prompt)
    _check_contact_data(payload)
