"""Private CV document metadata (FR-71, NFR-06).

Internal document metadata is separated from the public API
representation to avoid exposing private storage keys.
"""

from datetime import UTC, datetime
from typing import Self
from uuid import UUID, uuid4

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.profiles.cv_consent import (
    ConsentVersion,
    CvConsentReceipt,
)
from app.profiles.cv_pdf import MAX_CV_BYTES


class CvMetadataModel(BaseModel):
    """Common immutable document metadata behavior."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
    )


class CvDocument(CvMetadataModel):
    """Internal metadata for one privately stored CV."""

    id: UUID
    user_id: UUID
    storage_key: UUID

    size_bytes: int = Field(
        strict=True,
        gt=0,
        le=MAX_CV_BYTES,
    )

    consent_version: ConsentVersion
    consented_at: AwareDatetime
    uploaded_at: AwareDatetime

    @field_validator("consented_at", "uploaded_at")
    @classmethod
    def normalize_timestamp(
        cls,
        value: datetime,
    ) -> datetime:
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_document(self) -> Self:
        if self.id == self.storage_key:
            raise ValueError("Document and storage identities must be distinct.")

        if self.uploaded_at < self.consented_at:
            raise ValueError("Document upload must not precede consent.")

        return self


def create_cv_document(
    *,
    user_id: UUID,
    size_bytes: int,
    consent: CvConsentReceipt,
    now: datetime,
) -> CvDocument:
    """Create metadata with fresh server-generated identifiers.

    The caller must validate the PDF and obtain consent before
    creating or persisting this metadata.
    """
    return CvDocument(
        id=uuid4(),
        user_id=user_id,
        storage_key=uuid4(),
        size_bytes=size_bytes,
        consent_version=consent.consent_version,
        consented_at=consent.consented_at,
        uploaded_at=now,
    )


class CvDocumentOut(CvMetadataModel):
    """Public metadata for the authenticated student's current CV."""

    id: UUID

    size_bytes: int = Field(
        strict=True,
        gt=0,
        le=MAX_CV_BYTES,
    )

    consent_version: ConsentVersion
    consented_at: AwareDatetime
    uploaded_at: AwareDatetime

    @classmethod
    def of(
        cls,
        document: CvDocument,
    ) -> Self:
        """Explicitly map only approved public fields."""
        return cls(
            id=document.id,
            size_bytes=document.size_bytes,
            consent_version=document.consent_version,
            consented_at=document.consented_at,
            uploaded_at=document.uploaded_at,
        )
