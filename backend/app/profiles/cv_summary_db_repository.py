"""PostgreSQL CV summary persistence with durable processing leases."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.cv_summary.models import CvSummaryResult
from app.profiles.cv_summary_repository import (
    MAX_SUMMARY_ATTEMPTS,
    CvSummaryRepository,
    SummaryClaim,
    SummaryTransactionFactory,
)
from app.profiles.db_repository import SqlProfileRepository
from app.profiles.service import ProfileAccessDenied

# Positive infinity represents a deterministic rejection: the unchanged
# document has no eligible retry. Keep the persisted pending/ready contract
# and derive public terminal states without changing the migration chain.
_GET_CURRENT = text(
    """
    SELECT
        document.consent_version,
        CASE
            WHEN summary.status = 'pending'
                AND summary.next_attempt_at = 'infinity'::timestamptz
                THEN 'unsupported'
            WHEN summary.status = 'pending'
                AND summary.attempt_count >= :max_attempts
                AND (
                    summary.claim_token IS NULL
                    OR summary.lease_until <= clock_timestamp()
                )
                THEN 'exhausted'
            ELSE summary.status
        END AS status,
        summary.summary
    FROM cv_documents AS document
    JOIN cv_summaries AS summary
      ON summary.cv_document_id = document.id
    WHERE document.user_id = :user_id
    """
)

_CLAIM_NEXT = text(
    """
    WITH candidate AS (
        SELECT
            summary.cv_document_id,
            document.user_id,
            document.storage_key,
            document.consent_version,
            account.name AS account_name
        FROM cv_summaries AS summary
        JOIN cv_documents AS document
          ON document.id = summary.cv_document_id
        JOIN users AS account
          ON account.id = document.user_id
        WHERE summary.status = 'pending'
          AND summary.attempt_count < :max_attempts
          AND summary.next_attempt_at <= clock_timestamp()
          AND (
              summary.claim_token IS NULL
              OR summary.lease_until <= clock_timestamp()
          )
          AND document.consent_version = :consent_version
          AND account.role = 'student'
          AND account.verified_at IS NOT NULL
          AND account.suspended_at IS NULL
        ORDER BY
            summary.next_attempt_at,
            summary.cv_document_id
        LIMIT 1
        FOR UPDATE OF summary SKIP LOCKED
    )
    UPDATE cv_summaries AS summary
    SET
        attempt_count = summary.attempt_count + 1,
        claim_token = :token,
        lease_until = clock_timestamp()
            + make_interval(
                secs => CAST(:lease_seconds AS double precision)
            ),
        updated_at = clock_timestamp()
    FROM candidate
    WHERE summary.cv_document_id = candidate.cv_document_id
    RETURNING
        summary.cv_document_id AS document_id,
        candidate.user_id,
        candidate.storage_key,
        candidate.consent_version,
        summary.claim_token AS token,
        summary.attempt_count,
        summary.lease_until,
        candidate.account_name
    """
)

_IS_CURRENT = text(
    """
    SELECT EXISTS (
        SELECT 1
        FROM cv_summaries AS summary
        JOIN cv_documents AS document
          ON document.id = summary.cv_document_id
        JOIN users AS account
          ON account.id = document.user_id
        WHERE document.id = :document_id
          AND document.user_id = :user_id
          AND document.storage_key = :storage_key
          AND document.consent_version = :consent_version
          AND account.role = 'student'
          AND account.verified_at IS NOT NULL
          AND account.suspended_at IS NULL
          AND summary.status = 'pending'
          AND summary.claim_token = :token
          AND summary.attempt_count = :attempt_count
          AND summary.lease_until > clock_timestamp()
    )
    """
)

_LOCK_SUMMARY_FOR_DISPATCH = text(
    """
    SELECT cv_document_id
    FROM cv_summaries
    WHERE cv_document_id = :document_id
    FOR UPDATE
    """
)

_RECORD_DISPATCH = text(
    """
    INSERT INTO cv_summary_dispatch_intents (
        dispatch_id, owner_id, cv_document_id, claim_token
    ) VALUES (:dispatch_id, :owner_id, :document_id, :token)
    RETURNING dispatch_id
    """
)

_SETTLE_DISPATCH = text(
    """
    DELETE FROM cv_summary_dispatch_intents
    WHERE dispatch_id = :dispatch_id
      AND owner_id = :owner_id
      AND cv_document_id = :document_id
      AND claim_token = :token
    RETURNING dispatch_id
    """
)

_RELEASE_UNUSED = text(
    """
    UPDATE cv_summaries AS summary
    SET
        attempt_count = summary.attempt_count - 1,
        claim_token = NULL,
        lease_until = NULL,
        next_attempt_at = clock_timestamp()
            + make_interval(
                secs => CAST(:retry_seconds AS double precision)
            ),
        updated_at = clock_timestamp()
    FROM cv_documents AS document
    WHERE summary.cv_document_id = document.id
      AND document.id = :document_id
      AND document.user_id = :user_id
      AND document.storage_key = :storage_key
      AND document.consent_version = :consent_version
      AND summary.status = 'pending'
      AND summary.claim_token = :token
      AND summary.attempt_count = :attempt_count
      AND summary.attempt_count > 0
      AND summary.lease_until > clock_timestamp()
    RETURNING summary.cv_document_id
    """
)

_FINISH = text(
    """
    UPDATE cv_summaries AS summary
    SET
        status = CASE WHEN :status = 'unsupported' THEN 'pending' ELSE :status END,
        summary = CAST(:payload AS jsonb),
        claim_token = NULL,
        lease_until = NULL,
        next_attempt_at = CASE
            WHEN :status = 'unsupported' THEN 'infinity'::timestamptz
            ELSE clock_timestamp()
                + make_interval(
                    secs => CAST(:retry_seconds AS double precision)
                )
        END,
        updated_at = clock_timestamp()
    FROM cv_documents AS document
    WHERE summary.cv_document_id = document.id
      AND document.id = :document_id
      AND document.user_id = :user_id
      AND document.storage_key = :storage_key
      AND document.consent_version = :consent_version
      AND summary.status = 'pending'
      AND summary.claim_token = :token
      AND summary.attempt_count = :attempt_count
      AND summary.lease_until > clock_timestamp()
    RETURNING summary.cv_document_id
    """
)


def _claim_parameters(
    claim: SummaryClaim,
) -> dict:
    return {
        "document_id": claim.document_id,
        "user_id": claim.user_id,
        "storage_key": claim.storage_key,
        "consent_version": claim.consent_version,
        "token": claim.token,
        "attempt_count": claim.attempt_count,
    }


class SqlCvSummaryRepository:
    """Operate on existing document-specific summary records."""

    def __init__(
        self,
        session: AsyncSession,
    ) -> None:
        self._session = session
        self._profiles = SqlProfileRepository(session)

    def _require_transaction(self) -> None:
        if not self._session.in_transaction():
            raise RuntimeError("CV summary repository requires an active transaction.")

    async def get_current(
        self,
        user_id: UUID,
        *,
        consent_version: str,
    ) -> CvSummaryResult | None:
        self._require_transaction()

        if not await self._profiles.lock_student(user_id):
            raise ProfileAccessDenied("Student account is not eligible to access a CV summary.")

        result = await self._session.execute(
            _GET_CURRENT,
            {"user_id": user_id, "max_attempts": MAX_SUMMARY_ATTEMPTS},
        )

        row = result.mappings().one_or_none()

        if row is None:
            return None

        if row["consent_version"] != consent_version:
            return CvSummaryResult(status="pending")

        return CvSummaryResult.model_validate(
            {
                "status": row["status"],
                "summary": row["summary"],
            }
        )

    async def claim_next(
        self,
        *,
        consent_version: str,
        lease_duration: timedelta,
    ) -> SummaryClaim | None:
        self._require_transaction()

        if lease_duration <= timedelta(0):
            raise ValueError("Summary lease duration must be positive.")

        result = await self._session.execute(
            _CLAIM_NEXT,
            {
                "consent_version": consent_version,
                "max_attempts": MAX_SUMMARY_ATTEMPTS,
                "token": uuid4(),
                "lease_seconds": lease_duration.total_seconds(),
            },
        )

        row = result.mappings().one_or_none()

        if row is None:
            return None

        return SummaryClaim(**dict(row))

    async def is_current(
        self,
        claim: SummaryClaim,
    ) -> bool:
        self._require_transaction()

        result = await self._session.execute(
            _IS_CURRENT,
            _claim_parameters(claim),
        )

        return bool(result.scalar_one())

    async def authorize_dispatch(self, claim: SummaryClaim) -> bool:
        self._require_transaction()

        # Lifecycle mutations lock the student first. Claim replacement
        # locks the summary. Check identity and the clock AFTER both locks.
        if not await self._profiles.lock_student(claim.user_id):
            return False
        locked = await self._session.execute(
            _LOCK_SUMMARY_FOR_DISPATCH,
            {"document_id": claim.document_id},
        )
        if locked.scalar_one_or_none() is None:
            return False
        return await self.is_current(claim)

    async def record_dispatch(self, claim: SummaryClaim, dispatch_id: UUID) -> bool:
        self._require_transaction()
        # The authorization locks are held through insertion and commit.
        if not await self.authorize_dispatch(claim):
            return False
        result = await self._session.execute(
            _RECORD_DISPATCH,
            {
                "dispatch_id": dispatch_id,
                "owner_id": claim.user_id,
                "document_id": claim.document_id,
                "token": claim.token,
            },
        )
        return result.scalar_one_or_none() == dispatch_id

    async def settle_dispatch(self, claim: SummaryClaim, dispatch_id: UUID) -> bool:
        self._require_transaction()
        # Do not acquire account or summary locks: they may no longer exist.
        result = await self._session.execute(
            _SETTLE_DISPATCH,
            {
                "dispatch_id": dispatch_id,
                "owner_id": claim.user_id,
                "document_id": claim.document_id,
                "token": claim.token,
            },
        )
        return result.scalar_one_or_none() == dispatch_id

    async def release_unused_claim(
        self,
        claim: SummaryClaim,
        *,
        retry_delay: timedelta,
    ) -> bool:
        self._require_transaction()

        if retry_delay <= timedelta(0):
            raise ValueError("Summary retry delay must be positive.")

        # Match the student-first lock order used by finish and CV mutation.
        if not await self._profiles.lock_student(claim.user_id):
            return False

        released = await self._session.execute(
            _RELEASE_UNUSED,
            {
                **_claim_parameters(claim),
                "retry_seconds": retry_delay.total_seconds(),
            },
        )

        return released.scalar_one_or_none() is not None

    async def finish(
        self,
        claim: SummaryClaim,
        result: CvSummaryResult,
        *,
        retry_delay: timedelta,
    ) -> bool:
        self._require_transaction()

        if retry_delay <= timedelta(0):
            raise ValueError("Summary retry delay must be positive.")

        # Revalidate in case a caller mutated an existing Pydantic
        # result after its original construction.
        result = CvSummaryResult.model_validate(
            result.model_dump(),
        )

        if result.status == "exhausted":
            raise ValueError("Exhausted is a derived summary state.")

        # Maintain the lifecycle's student-first mutation lock order.
        # Account deletion and CV replacement also lock this row.
        if not await self._profiles.lock_student(claim.user_id):
            return False

        # A summary with no paragraph and no inferred interest is stored with the two list
        # keys only, as before the migration cv_summary_highlights.
        payload = (
            result.summary.model_dump_json(exclude_defaults=True)
            if result.summary is not None
            else None
        )

        updated = await self._session.execute(
            _FINISH,
            {
                **_claim_parameters(claim),
                "status": result.status,
                "payload": payload,
                "retry_seconds": retry_delay.total_seconds(),
            },
        )

        return updated.scalar_one_or_none() is not None


def create_summary_transactions(
    sessions: async_sessionmaker[AsyncSession],
) -> SummaryTransactionFactory:
    """Create independent PostgreSQL summary transactions."""

    @asynccontextmanager
    async def transaction() -> AsyncIterator[CvSummaryRepository]:
        async with sessions.begin() as session:
            yield SqlCvSummaryRepository(session)

    return transaction
