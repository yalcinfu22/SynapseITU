"""Private CV lifecycle orchestration (FR-19, FR-71, NFR-06).

The service owns transaction boundaries for CV operations.

Upload reservations are committed before private filesystem
writes. Document activation and retirement are atomic database
operations.

Physical cleanup is performed separately through durable
file-operation intents.
"""

import asyncio
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timedelta
from uuid import UUID

from app.profiles.cv_consent import (
    CvConsentDisclosure,
    CvConsentPolicy,
    CvConsentRequest,
    confirm_cv_consent,
    require_consent_policy,
)
from app.profiles.cv_models import (
    CvDocument,
    create_cv_document,
)
from app.profiles.cv_pdf import PdfTextExtractor
from app.profiles.cv_repository import (
    CvFileIntent,
    CvRepository,
)
from app.profiles.cv_storage import PrivateCvStorage
from app.profiles.service import ProfileAccessDenied

CvTransactionFactory = Callable[
    [],
    AbstractAsyncContextManager[CvRepository],
]


class CvUploadExpired(RuntimeError):
    """The reserved private storage identity cannot be activated."""


class CvDocumentService:
    """Manage the authenticated student's private CV lifecycle."""

    def __init__(
        self,
        *,
        transactions: CvTransactionFactory,
        storage: PrivateCvStorage,
        extractor: PdfTextExtractor,
        consent_policy: CvConsentPolicy | None,
        upload_window: timedelta,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if upload_window <= timedelta(0):
            raise ValueError("Upload window must be positive.")

        self._transactions = transactions
        self._storage = storage
        self._extractor = extractor
        self._consent_policy = consent_policy
        self._upload_window = upload_window
        self._clock = clock

    async def _now(
        self,
        repository: CvRepository,
    ) -> datetime:
        """Use an injected test clock or the authoritative database clock."""
        if self._clock is not None:
            return self._clock()

        return await repository.current_time()

    @staticmethod
    async def _require_student(
        repository: CvRepository,
        user_id: UUID,
    ) -> None:
        """Lock and recheck the authoritative student account."""
        if not await repository.lock_student(user_id):
            raise ProfileAccessDenied("Student account is not eligible to manage a CV.")

    @staticmethod
    def _require_upload_intent(
        intent: CvFileIntent | None,
        document: CvDocument,
        *,
        now: datetime,
    ) -> CvFileIntent:
        """Require a matching, eligible staged-upload reservation."""
        if (
            intent is None
            or intent.storage_key != document.storage_key
            or intent.owner_id != document.user_id
            or not intent.can_activate(now)
        ):
            raise CvUploadExpired("The CV upload reservation has expired or is unavailable.")

        return intent

    async def _store_private_file(
        self,
        storage_key: UUID,
        content: bytes,
    ) -> None:
        """Store a private file without blocking the event loop.

        Cancellation must not release the surrounding transaction
        while the worker thread is still writing the private file.
        """

        task = asyncio.create_task(
            asyncio.to_thread(
                self._storage.store,
                storage_key,
                content,
            ),
        )

        try:
            await asyncio.shield(task)

        except asyncio.CancelledError:
            # Cancelling the awaiting coroutine cannot forcibly stop
            # an already running filesystem worker thread.
            #
            # Drain the worker before allowing the caller's database
            # transaction to roll back and release its locks.

            while not task.done():
                try:
                    await asyncio.shield(task)

                except asyncio.CancelledError:
                    continue

                except Exception:
                    break

            if not task.cancelled():
                # Retrieve any worker exception so it does not become
                # an unhandled background task exception.
                task.exception()

            raise

    async def get_consent_disclosure(
        self,
        user_id: UUID,
    ) -> CvConsentDisclosure:
        """Return the current authoritative CV processing disclosure.

        Recheck the student account before returning the policy.

        An unconfigured policy fails closed. An explicitly configured
        local-only policy is valid.

        This operation does not record consent, read a private file
        or invoke PDF extraction.
        """

        async with self._transactions() as repository:
            await self._require_student(repository, user_id)

            policy = require_consent_policy(
                self._consent_policy,
            )

            return policy.disclosure()

    async def get(
        self,
        user_id: UUID,
    ) -> CvDocument | None:
        """Read the student's current private CV metadata."""

        async with self._transactions() as repository:
            await self._require_student(repository, user_id)

            return await repository.get_current(user_id)

    async def upload(
        self,
        user_id: UUID,
        *,
        content: bytes,
        consent: CvConsentRequest,
    ) -> CvDocument:
        """Upload or safely replace the student's current CV.

        A failed replacement does not invalidate the existing
        document.

        Interrupted file operations remain recoverable through
        independently committed upload reservations.
        """

        # Transaction 1: authorize and validate consent using
        # the authoritative database clock.
        async with self._transactions() as repository:
            await self._require_student(repository, user_id)

            # Consent must be explicit and match the authoritative
            # processing policy before PDF validation or extraction.
            receipt = confirm_cv_consent(
                self._consent_policy,
                consent,
                now=await self._now(repository),
            )

        # PDF extraction is synchronous and potentially expensive.
        # Perform it outside the database transaction and event loop.
        #
        # Extracted text is deliberately not persisted here.
        # Summary processing will be integrated separately.
        await asyncio.to_thread(
            self._extractor.extract,
            content,
        )

        # Transaction 2: commit a durable recovery reservation before
        # any private file is created.
        async with self._transactions() as repository:
            await self._require_student(repository, user_id)

            document = create_cv_document(
                user_id=user_id,
                size_bytes=len(content),
                consent=receipt,
                now=await self._now(repository),
            )

            intent = CvFileIntent(
                storage_key=document.storage_key,
                owner_id=document.user_id,
                purpose="staged_upload",
                due_at=document.uploaded_at + self._upload_window,
            )

            await repository.reserve_upload(intent)

        # Transaction 3: hold the authoritative student lock and
        # storage-intent lock throughout the file write and activation.
        async with self._transactions() as repository:
            await self._require_student(repository, user_id)

            locked_intent = await repository.lock_file_intent(
                document.storage_key,
            )

            active_intent = self._require_upload_intent(
                locked_intent,
                document,
                now=await self._now(repository),
            )

            await self._store_private_file(
                document.storage_key,
                content,
            )

            # A slow file operation must not activate an upload
            # after its reservation has expired.
            activation_time = await self._now(repository)

            self._require_upload_intent(
                active_intent,
                document,
                now=activation_time,
            )

            await repository.activate_upload(
                document,
                now=activation_time,
            )

        return document

    async def delete(
        self,
        user_id: UUID,
    ) -> bool:
        """Invalidate the current CV and schedule durable cleanup.

        Returns whether a current document existed.

        A successful return means the metadata transaction has
        committed, not that physical file deletion has completed.
        """

        async with self._transactions() as repository:
            await self._require_student(repository, user_id)

            return await repository.delete_current(
                user_id,
                now=await self._now(repository),
            )
