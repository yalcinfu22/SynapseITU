"""Explicit, version-bound CV consent (FR-19, FR-71).

Consent is bound to the policy revision and every configured
external service receiving CV data.

An absent policy is not equivalent to a configured local-only
processing policy.
"""

import hashlib
import json
from datetime import UTC, datetime
from typing import Annotated

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    StrictBool,
    StringConstraints,
    field_validator,
)

ConsentVersion = Annotated[
    str,
    StringConstraints(
        strict=True,
        pattern=r"^[0-9a-f]{64}$",
        min_length=64,
        max_length=64,
    ),
]

PolicyText = Annotated[
    str,
    StringConstraints(
        strict=True,
        strip_whitespace=True,
        min_length=1,
        max_length=200,
    ),
]

ERROR_MESSAGES = {
    "cv_consent_required": ("Explicit consent is required before uploading a CV."),
    "cv_consent_outdated": (
        "The CV processing policy has changed. Review the current policy and consent again."
    ),
    "cv_consent_not_configured": ("CV processing consent is not configured."),
}


class CvConsentError(ValueError):
    """A sanitized consent failure with a stable error code."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(ERROR_MESSAGES[code])


class ConsentModel(BaseModel):
    """Immutable consent data with no unexpected fields."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
    )


class CvConsentDisclosure(ConsentModel):
    """Information presented to the student before uploading."""

    consent_version: ConsentVersion
    external_services: tuple[PolicyText, ...]


class CvConsentPolicy(ConsentModel):
    """Authoritative server-side processing policy.

    The revision must change when the meaning of the disclosure,
    purposes of processing or other material consent terms change.

    External recipients must reflect the actual configured data flow.
    An empty tuple is valid only for explicitly configured local-only
    processing.
    """

    revision: PolicyText
    external_services: tuple[PolicyText, ...]

    @field_validator("external_services")
    @classmethod
    def validate_external_services(
        cls,
        values: tuple[str, ...],
    ) -> tuple[str, ...]:
        normalized = [" ".join(value.split()) for value in values]

        keys = [value.casefold() for value in normalized]

        if len(keys) != len(set(keys)):
            raise ValueError("External service names must be unique.")

        return tuple(normalized)

    @property
    def version(self) -> str:
        """Deterministic identifier for the current disclosure."""
        payload = json.dumps(
            {
                "revision": self.revision,
                "external_services": self.external_services,
            },
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("ascii")

        return hashlib.sha256(payload).hexdigest()

    def disclosure(self) -> CvConsentDisclosure:
        return CvConsentDisclosure(
            consent_version=self.version,
            external_services=self.external_services,
        )


class CvConsentRequest(ConsentModel):
    """The student's explicit acknowledgment of the current policy."""

    accepted: StrictBool
    consent_version: ConsentVersion


class CvConsentReceipt(ConsentModel):
    """Server-generated metadata recording accepted consent."""

    consent_version: ConsentVersion
    consented_at: AwareDatetime

    @field_validator("consented_at")
    @classmethod
    def normalize_timestamp(
        cls,
        value: datetime,
    ) -> datetime:
        return value.astimezone(UTC)


def require_consent_policy(
    policy: CvConsentPolicy | None,
) -> CvConsentPolicy:
    """Fail closed if actual processing recipients are not configured."""
    if policy is None:
        raise CvConsentError("cv_consent_not_configured")

    return policy


def confirm_cv_consent(
    policy: CvConsentPolicy | None,
    request: CvConsentRequest,
    *,
    now: datetime,
) -> CvConsentReceipt:
    """Validate explicit consent before any CV processing."""
    current = require_consent_policy(policy)

    if not request.accepted:
        raise CvConsentError("cv_consent_required")

    if request.consent_version != current.version:
        raise CvConsentError("cv_consent_outdated")

    return CvConsentReceipt(
        consent_version=current.version,
        consented_at=now,
    )
