"""PostgreSQL persistence for private CV documents and recovery intents.

The repository operates within caller-managed transactions.

Document retirement relies on the database deletion trigger.
The transaction factory creates a fresh session and repository
for each independent lifecycle or cleanup transaction.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.profiles.cv_models import CvDocument
from app.profiles.cv_repository import (
    MAX_CLEANUP_ATTEMPTS,
    CvFileIntent,
    CvRepository,
)
from app.profiles.cv_service import CvTransactionFactory
from app.profiles.db_repository import SqlProfileRepository
from app.profiles.service import ProfileAccessDenied

_GET_CURRENT = text(
    """
    SELECT
        id,
        user_id,
        storage_key,
        size_bytes,
        consent_version,
        consented_at,
        uploaded_at
    FROM cv_documents
    WHERE user_id = :user_id
    """
)

_STORAGE_KEY_ACTIVE = text(
    """
    SELECT EXISTS (
        SELECT 1
        FROM cv_documents
        WHERE storage_key = :storage_key
    )
    """
)

_RESERVE_UPLOAD = text(
    """
    INSERT INTO cv_file_intents (
        storage_key,
        owner_id,
        purpose,
        due_at,
        failed_attempts
    )
    SELECT
        :storage_key,
        :owner_id,
        'staged_upload',
        :due_at,
        0
    WHERE NOT EXISTS (
        SELECT 1
        FROM cv_documents
        WHERE storage_key = :storage_key
    )
    RETURNING storage_key
    """
)

_LOCK_FILE_INTENT = text(
    """
    SELECT
        storage_key,
        owner_id,
        purpose,
        due_at,
        failed_attempts
    FROM cv_file_intents
    WHERE storage_key = :storage_key
    FOR UPDATE
    """
)

_ENSURE_PROFILE = text(
    """
    INSERT INTO student_profiles (user_id)
    VALUES (:user_id)
    ON CONFLICT (user_id) DO NOTHING
    """
)

_DELETE_CURRENT = text(
    """
    DELETE FROM cv_documents
    WHERE user_id = :user_id
    RETURNING id
    """
)

_INSERT_DOCUMENT = text(
    """
    INSERT INTO cv_documents (
        id,
        user_id,
        storage_key,
        size_bytes,
        consent_version,
        consented_at,
        uploaded_at
    )
    VALUES (
        :id,
        :user_id,
        :storage_key,
        :size_bytes,
        :consent_version,
        :consented_at,
        :uploaded_at
    )
    """
)

_INSERT_PENDING_SUMMARY = text(
    """
    INSERT INTO cv_summaries (
        cv_document_id,
        status,
        summary
    )
    VALUES (
        :document_id,
        'pending',
        NULL
    )
    """
)

_DELETE_FILE_INTENT = text(
    """
    DELETE FROM cv_file_intents
    WHERE storage_key = :storage_key
    RETURNING storage_key
    """
)

_CLAIM_DUE_CLEANUP = text(
    """
    SELECT
        intent.storage_key,
        intent.owner_id,
        intent.purpose,
        intent.due_at,
        intent.failed_attempts
    FROM cv_file_intents AS intent
    WHERE intent.due_at <= :now
      AND intent.failed_attempts < :max_attempts
      AND NOT EXISTS (
          SELECT 1
          FROM cv_documents AS document
          WHERE document.storage_key = intent.storage_key
      )
    ORDER BY intent.due_at, intent.storage_key
    LIMIT 1
    FOR UPDATE OF intent SKIP LOCKED
    """
)

_SAVE_CLEANUP_FAILURE = text(
    """
    UPDATE cv_file_intents
    SET
        due_at = :due_at,
        failed_attempts = :failed_attempts
    WHERE storage_key = :storage_key
      AND owner_id = :owner_id
      AND purpose = :purpose
      AND failed_attempts = :previous_attempts
      AND due_at = :previous_due_at
    RETURNING storage_key
    """
)


class SqlCvRepository:
    """Persist private CV state using an existing AsyncSession.

    Repository instances are scoped to one transaction and must
    not be reused after that transaction ends.

    Concurrent operations follow the student-first locking order.
    Cleanup operations lock only their file-intent records.
    """

    def __init__(
        self,
        session: AsyncSession,
    ) -> None:
        self._session = session

        self._profiles = SqlProfileRepository(session)

        self._claimed: dict[UUID, CvFileIntent] = {}

    def _require_transaction(self) -> None:
        if not self._session.in_transaction():
            raise RuntimeError("CV repository requires an active transaction.")

    async def _require_student(
        self,
        user_id: UUID,
    ) -> None:
        if not await self.lock_student(user_id):
            raise ProfileAccessDenied("Student account is not eligible to manage a CV.")

    async def _storage_key_is_active(
        self,
        storage_key: UUID,
    ) -> bool:
        result = await self._session.execute(
            _STORAGE_KEY_ACTIVE,
            {"storage_key": storage_key},
        )

        return bool(result.scalar_one())

    async def current_time(self) -> datetime:
        """Read the authoritative PostgreSQL wall-clock time."""

        self._require_transaction()

        result = await self._session.execute(
            text("SELECT clock_timestamp()"),
        )

        return result.scalar_one()

    async def lock_student(
        self,
        user_id: UUID,
    ) -> bool:
        """Reuse the authoritative profile account lock."""

        self._require_transaction()

        return await self._profiles.lock_student(user_id)

    async def get_current(
        self,
        user_id: UUID,
    ) -> CvDocument | None:
        """Read the current document's validated private metadata."""

        self._require_transaction()

        result = await self._session.execute(
            _GET_CURRENT,
            {"user_id": user_id},
        )

        row = result.mappings().one_or_none()

        if row is None:
            return None

        return CvDocument.model_validate(dict(row))

    async def reserve_upload(
        self,
        intent: CvFileIntent,
    ) -> None:
        """Insert a fresh, independently committed upload intent."""

        self._require_transaction()

        if intent.purpose != "staged_upload" or intent.failed_attempts != 0:
            raise ValueError("Upload reservation must be a fresh staged intent.")

        await self._require_student(intent.owner_id)
        result = await self._session.execute(
            _RESERVE_UPLOAD,
            {
                "storage_key": intent.storage_key,
                "owner_id": intent.owner_id,
                "due_at": intent.due_at,
            },
        )

        if result.scalar_one_or_none() is None:
            raise ValueError("Storage identity belongs to an active CV.")

    async def lock_file_intent(
        self,
        storage_key: UUID,
    ) -> CvFileIntent | None:
        """Lock a recovery record until transaction completion."""

        self._require_transaction()

        result = await self._session.execute(
            _LOCK_FILE_INTENT,
            {"storage_key": storage_key},
        )

        row = result.mappings().one_or_none()

        if row is None:
            return None

        return CvFileIntent.model_validate(dict(row))

    async def activate_upload(
        self,
        document: CvDocument,
        *,
        now: datetime,
    ) -> None:
        """Activate a new document and retire the previous document.

        The caller must have successfully written the private file.

        Document metadata, pending summary, retirement and intent
        consumption all participate in the same transaction.
        """

        self._require_transaction()

        # Acquire or recheck locks in the established order.
        await self._require_student(document.user_id)

        intent = await self.lock_file_intent(
            document.storage_key,
        )

        if intent is None or not intent.can_activate(now):
            raise ValueError("Upload reservation is missing or ineligible.")
        if intent.owner_id != document.user_id:
            raise ValueError("Upload reservation owner does not match document owner.")

        if await self._storage_key_is_active(
            document.storage_key,
        ):
            raise ValueError("Storage identity belongs to an active CV.")

        current = await self.get_current(
            document.user_id,
        )

        if current is not None and current.id == document.id:
            raise ValueError("Replacement requires a new document identity.")

        # CV upload is allowed before structured profile completion.
        # Never overwrite an existing student's profile sections.
        await self._session.execute(
            _ENSURE_PROFILE,
            {"user_id": document.user_id},
        )

        # The existing database trigger queues the old storage key.
        # Its summary is removed through the foreign-key cascade.
        await self._session.execute(
            _DELETE_CURRENT,
            {"user_id": document.user_id},
        )

        await self._session.execute(
            _INSERT_DOCUMENT,
            document.model_dump(),
        )

        await self._session.execute(
            _INSERT_PENDING_SUMMARY,
            {"document_id": document.id},
        )

        result = await self._session.execute(
            _DELETE_FILE_INTENT,
            {"storage_key": document.storage_key},
        )

        if result.scalar_one_or_none() is None:
            raise RuntimeError("Upload reservation disappeared during activation.")

    async def delete_current(
        self,
        user_id: UUID,
        *,
        now: datetime,
    ) -> bool:
        """Remove current metadata and queue durable file cleanup.

        The database trigger supplies the retirement timestamp
        using the PostgreSQL clock.
        """

        self._require_transaction()

        await self._require_student(user_id)

        result = await self._session.execute(
            _DELETE_CURRENT,
            {"user_id": user_id},
        )

        return result.scalar_one_or_none() is not None

    async def claim_due_cleanup(
        self,
        *,
        now: datetime,
    ) -> CvFileIntent | None:
        """Claim one due recovery record without waiting on workers."""

        self._require_transaction()

        result = await self._session.execute(
            _CLAIM_DUE_CLEANUP,
            {
                "now": now,
                "max_attempts": MAX_CLEANUP_ATTEMPTS,
            },
        )

        row = result.mappings().one_or_none()

        if row is None:
            return None

        intent = CvFileIntent.model_validate(dict(row))

        if not intent.eligible_for_cleanup(now):
            raise RuntimeError("Database returned an ineligible cleanup record.")

        # Recheck after obtaining the file-intent lock.
        if await self._storage_key_is_active(
            intent.storage_key,
        ):
            raise RuntimeError("Cannot claim an active CV storage identity.")

        self._claimed[intent.storage_key] = intent

        return intent

    def _require_claim(
        self,
        storage_key: UUID,
    ) -> CvFileIntent:
        """Require a cleanup claim from this transaction."""

        self._require_transaction()

        intent = self._claimed.get(storage_key)

        if intent is None:
            raise RuntimeError("File cleanup requires a locked recovery claim.")

        return intent

    async def complete_cleanup(
        self,
        storage_key: UUID,
    ) -> None:
        """Remove a claimed record after physical deletion."""

        self._require_claim(storage_key)

        if await self._storage_key_is_active(storage_key):
            raise RuntimeError("Cannot complete cleanup of an active CV.")

        result = await self._session.execute(
            _DELETE_FILE_INTENT,
            {"storage_key": storage_key},
        )

        if result.scalar_one_or_none() is None:
            raise RuntimeError("Claimed cleanup record disappeared.")

        del self._claimed[storage_key]

    async def save_cleanup_failure(
        self,
        intent: CvFileIntent,
    ) -> None:
        """Persist one validated failure-state transition."""

        previous = self._require_claim(
            intent.storage_key,
        )

        if (
            intent.purpose != previous.purpose
            or intent.owner_id != previous.owner_id
            or intent.failed_attempts != previous.failed_attempts + 1
            or intent.due_at <= previous.due_at
        ):
            raise ValueError("Invalid cleanup failure-state transition.")

        if await self._storage_key_is_active(
            intent.storage_key,
        ):
            raise RuntimeError("Cannot update cleanup of an active CV.")

        result = await self._session.execute(
            _SAVE_CLEANUP_FAILURE,
            {
                "storage_key": intent.storage_key,
                "owner_id": intent.owner_id,
                "purpose": intent.purpose,
                "due_at": intent.due_at,
                "failed_attempts": intent.failed_attempts,
                "previous_attempts": previous.failed_attempts,
                "previous_due_at": previous.due_at,
            },
        )

        if result.scalar_one_or_none() is None:
            raise RuntimeError("Claimed cleanup record changed unexpectedly.")

        del self._claimed[intent.storage_key]


def create_cv_transactions(
    sessions: async_sessionmaker[AsyncSession],
) -> CvTransactionFactory:
    """Create independently committed PostgreSQL CV transactions.

    Use PostgreSQL's READ COMMITTED isolation level.

    Each invocation creates a fresh session, transaction and
    repository. Normal exit commits; exceptional exit rolls back.
    """

    @asynccontextmanager
    async def transaction() -> AsyncIterator[CvRepository]:
        async with sessions.begin() as session:
            yield SqlCvRepository(session)

    return transaction
