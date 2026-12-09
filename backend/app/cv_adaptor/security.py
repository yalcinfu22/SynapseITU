"""Supplementary CV Adaptor security safeguards (NFR-07, NFR-23).

Bind adaptations to their original requirements and reject
detectable contact information before AI dispatch.

These safeguards do not replace production consent,
authorization or comprehensive personal-data protection.
"""

import json
from collections.abc import Sequence
from hashlib import sha256

from app.eligibility.models import Requirement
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


def _check_contact_data(value: object) -> None:
    """Inspect strings and nested JSON data for contact information."""

    if isinstance(value, str):
        if remove_contacts(value) != value:
            raise ValueError("Potential personal data in CV Adaptor prompt.")

    elif isinstance(value, dict):
        for key, item in value.items():
            _check_contact_data(key)
            _check_contact_data(item)

    elif isinstance(value, list):
        for item in value:
            _check_contact_data(item)


def validate_prompt_privacy(prompt: str) -> None:
    """Reject detectable contact information in the outbound payload.

    Inspect the actual serialized prompt, including nested
    requirement values, identifiers and evidence excerpts.

    Reject rather than silently redact because changing evidence
    or requirement identifiers could invalidate grounding.

    Exception messages intentionally exclude private values.
    """

    payload = json.loads(prompt)

    _check_contact_data(payload)
