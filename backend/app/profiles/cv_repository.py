"""Private CV persistence and durable file recovery contracts.

Database transaction ownership belongs to the caller.

File intents must survive account and CV document deletion.
They contain application-generated storage identities, minimal owner
correlation and operational recovery metadata. Owner identifiers are
private and are retained only while recovery work remains outstanding.
"""

from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)

from app.profiles.cv_models import CvDocument

# NFR-18 permits at most three retries after an initial failure.
MAX_CLEANUP_ATTEMPTS = 4

CvFilePurpose = Literal[
    "staged_upload",
    "retired_document",
]


def _utc_time(value: datetime) -> datetime:
    """Require an aware timestamp and normalize it to UTC."""
    if value.utcoffset() is None:
        raise ValueError("Operation time must include a timezone.")

    return value.astimezone(UTC)


class CvFileIntent(BaseModel):
    """Durable recovery metadata for one private storage key.

    A staged upload is created before writing its private file.
    It can be activated only before its cleanup deadline.

    A retired document is never eligible for activation.
    It remains queued until its private file is removed.

    Exhausted records remain available for operational review.
    """

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
    )

    storage_key: UUID
    owner_id: UUID = Field(repr=False)

    purpose: CvFilePurpose

    due_at: AwareDatetime

    failed_attempts: int = Field(
        default=0,
        strict=True,
        ge=0,
        le=MAX_CLEANUP_ATTEMPTS,
    )

    @field_validator("due_at")
    @classmethod
    def normalize_timestamp(
        cls,
        value: datetime,
    ) -> datetime:
        return value.astimezone(UTC)

    @property
    def exhausted(self) -> bool:
        """Whether automatic cleanup attempts have been exhausted."""
        return self.failed_attempts >= MAX_CLEANUP_ATTEMPTS

    def can_activate(
        self,
        now: datetime,
    ) -> bool:
        """Whether this staged upload remains eligible for activation."""
        current_time = _utc_time(now)

        return (
            self.purpose == "staged_upload"
            and self.failed_attempts == 0
            and current_time < self.due_at
        )

    def eligible_for_cleanup(
        self,
        now: datetime,
    ) -> bool:
        """Whether an automatic cleanup attempt may be made."""
        current_time = _utc_time(now)

        return not self.exhausted and current_time >= self.due_at

    def after_failure(
        self,
        *,
        now: datetime,
        retry_delay: timedelta,
    ) -> Self:
        """Record a failed cleanup and calculate the next attempt time."""
        current_time = _utc_time(now)

        if not self.eligible_for_cleanup(current_time):
            raise ValueError("File is not eligible for a cleanup attempt.")

        if retry_delay <= timedelta(0):
            raise ValueError("Cleanup retry delay must be positive.")

        return type(self)(
            storage_key=self.storage_key,
            owner_id=self.owner_id,
            purpose=self.purpose,
            due_at=current_time + retry_delay,
            failed_attempts=self.failed_attempts + 1,
        )


class CvRepository(Protocol):
    """Private CV persistence within caller-managed transactions.

    User-facing operations must lock and recheck the authoritative
    student row before modifying document metadata.

    Operations requiring both student and file-intent locks acquire
    the student lock first. Cleanup workers acquire only file-intent
    locks.

    Locks remain held until the caller commits or rolls back.
    """

    async def current_time(self) -> datetime:
        """Return the authoritative database time for CV operations."""
        ...

    async def lock_student(
        self,
        user_id: UUID,
    ) -> bool:
        """Lock an active, verified student account."""
        ...

    async def get_current(
        self,
        user_id: UUID,
    ) -> CvDocument | None:
        """Return the student's current CV metadata, if present."""
        ...

    async def reserve_upload(
        self,
        intent: CvFileIntent,
    ) -> None:
        """Insert a fresh staged-upload intent.

        Reject duplicate storage keys and non-staged intents.
        Lock and recheck the eligible reservation owner.

        The caller must commit this reservation before writing
        the private file.
        """
        ...

    async def lock_file_intent(
        self,
        storage_key: UUID,
    ) -> CvFileIntent | None:
        """Lock a file intent until the transaction ends.

        An uploader must hold this lock while writing its file
        and activating the corresponding document.
        """
        ...

    async def activate_upload(
        self,
        document: CvDocument,
        *,
        now: datetime,
    ) -> None:
        """Atomically activate the newly stored document.

        Preconditions:
        - The authoritative student row is locked.
        - The matching staged-upload intent is locked.
        - The staged upload is eligible for activation.
        - The private file was successfully stored.

        Persist the new document, creating an empty profile row
        if required by the reviewed database contract.

        Remove obsolete document metadata and invalidate its
        dependent summary and other CV-derived personal data.

        Enqueue the previous storage key for cleanup and remove
        the new document's staged-upload intent.

        All metadata changes belong to the same transaction.
        """
        ...

    async def delete_current(
        self,
        user_id: UUID,
        *,
        now: datetime,
    ) -> bool:
        """Remove current CV metadata and enqueue private file cleanup.

        The authoritative student row must already be locked.

        Invalidate dependent summaries and other CV-derived data
        within the same transaction.

        Return False if no current CV exists.

        A successful return does not establish that the private
        file has already been physically deleted.
        """
        ...

    async def claim_due_cleanup(
        self,
        *,
        now: datetime,
    ) -> CvFileIntent | None:
        """Lock one due, non-exhausted recovery record.

        Concurrent cleanup workers must skip records already
        locked by other workers or upload operations.

        Never claim a storage key belonging to a current CV.
        """
        ...

    async def complete_cleanup(
        self,
        storage_key: UUID,
    ) -> None:
        """Remove a locked recovery record after successful deletion.

        A missing private file counts as successful deletion only within
        verified private storage.
        """
        ...

    async def save_cleanup_failure(
        self,
        intent: CvFileIntent,
    ) -> None:
        """Persist the next state of a locked recovery record.

        Preserve the storage identity and purpose, and require
        the failure count to advance by exactly one.

        Exhausted records must not be silently discarded.
        """
        ...
