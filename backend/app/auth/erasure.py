"""FR-09 PrepareErasure transaction planner across merged SynapseITU modules.

Joins the caller-owned deletion transaction started by ``SqlAccountDeletion``.
It coordinates row-level locks, fences concurrent profile/CV/AI/export writers,
reuses ``prepare_credit_erasure()`` and existing CV cleanup intents, preserves
approved anonymous/historical records, and fails closed on blockers or
unsupported non-CV storage obligations.

This module does NOT mount ``/auth/account-deletions``, implement the N-05
confirmation adapter, or delete external non-CV files.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.credits.erasure import prepare_credit_erasure
from app.errors import ApiError

# No production non-CV external file adapter is approved/mounted yet.
# Fail closed if any obligation declares an unsupported storage kind.
SUPPORTED_NON_CV_STORAGE_KINDS: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class PrivateStorageObligation:
    """Verified external storage obligation returned by a module collector."""

    object_id: UUID
    storage_kind: str
    resolved: bool = True


NonCvObligationCollector = Callable[
    [AsyncSession, UUID],
    Awaitable[tuple[PrivateStorageObligation, ...]],
]


def _blocked() -> ApiError:
    return ApiError(409, "deletion_blocked", "Account deletion needs further review.")


def _validate_non_cv_obligations(
    obligations: tuple[PrivateStorageObligation, ...],
) -> tuple[UUID, ...]:
    object_ids: list[UUID] = []
    for obligation in obligations:
        if not isinstance(obligation, PrivateStorageObligation):
            raise _blocked()
        if not isinstance(obligation.object_id, UUID):
            raise _blocked()
        if not obligation.resolved:
            raise _blocked()
        if obligation.storage_kind not in SUPPORTED_NON_CV_STORAGE_KINDS:
            raise _blocked()
        object_ids.append(obligation.object_id)
    return tuple(dict.fromkeys(object_ids))


async def _no_non_cv_obligations(
    _db: AsyncSession, _user_id: UUID
) -> tuple[PrivateStorageObligation, ...]:
    """Current schema stores CVs in ``cv_file_intents`` and exports in DB ``bytea``."""
    return ()


async def prepare_account_erasure(
    db: AsyncSession,
    user_id: UUID,
    *,
    non_cv_collector: NonCvObligationCollector = _no_non_cv_obligations,
) -> tuple[UUID, ...]:
    """Coordinate module erasure inside the active account-deletion transaction.

    Must be called after ``SqlAccountDeletion`` acquires the admin membership
    advisory lock and the ``users`` row lock, and before ``DELETE FROM users``.
    Makes no external calls.
    """
    if not db.in_transaction():
        raise RuntimeError("Account erasure preparation requires an active transaction.")
    if not isinstance(user_id, UUID):
        raise TypeError("Erasure user identity must be a UUID.")

    params = {"uid": user_id}

    # Re-confirm exclusive ownership of the departing user row (re-entrant in tx).
    if not await db.scalar(text("SELECT true FROM users WHERE id=:uid FOR UPDATE"), params):
        raise _blocked()

    # Preserve governance and Yavuz's confirmed opportunity-owner blocking policy.
    if await db.scalar(
        text("SELECT EXISTS(SELECT 1 FROM admin_audit_events WHERE admin_id=:uid)"),
        params,
    ):
        raise _blocked()
    if await db.scalar(
        text("SELECT EXISTS(SELECT 1 FROM opportunities WHERE owner_id=:uid)"),
        params,
    ):
        raise ApiError(
            409,
            "owner_has_opportunities",
            "Accounts that own opportunities cannot be deleted.",
        )

    # Lock pending outbox intents and block if any external dispatch has started.
    pending_outbox = await db.scalars(
        text("""
            SELECT dispatch_started FROM outbox_events
            WHERE subject_id=:uid AND outcome IS NULL
            ORDER BY event_key FOR UPDATE
        """),
        params,
    )
    if any(pending_outbox):
        raise _blocked()

    # Fence profile and CV state following the user-first lock order used by
    # SqlProfileRepository, SqlCvRepository, and SqlCvSummaryRepository.
    await db.scalar(
        text("SELECT user_id FROM student_profiles WHERE user_id=:uid FOR UPDATE"),
        params,
    )
    cv_row = (
        await db.execute(
            text("""
                SELECT id, storage_key FROM cv_documents
                WHERE user_id=:uid
                FOR UPDATE
            """),
            params,
        )
    ).one_or_none()

    if cv_row is not None:
        # Matches SqlCvSummaryRepository.authorize_dispatch: users -> cv_summaries.
        # Deleting the user cascades cv_documents -> cv_summaries, fencing any
        # in-flight summary worker so its late finish returns "stale".
        await db.scalar(
            text("SELECT cv_document_id FROM cv_summaries WHERE cv_document_id=:doc_id FOR UPDATE"),
            {"doc_id": cv_row.id},
        )
        # Fail closed before the retirement trigger hits a duplicate key.
        if await db.scalar(
            text("SELECT EXISTS(SELECT 1 FROM cv_file_intents WHERE storage_key=:key)"),
            {"key": cv_row.storage_key},
        ):
            raise _blocked()

    # Lock existing CV cleanup intents without deleting them; CvCleanupWorker
    # owns physical file deletion and retry/exhaustion tracking.
    await db.execute(
        text("""
            SELECT storage_key FROM cv_file_intents
            WHERE owner_id=:uid
            ORDER BY storage_key FOR UPDATE
        """),
        params,
    )

    # Fence CV adaptor claims and adaptations before settled credit runs are removed.
    await db.execute(
        text("""
            SELECT run_id FROM cv_adaptor_claims
            WHERE student_id=:uid
            ORDER BY run_id FOR UPDATE
        """),
        params,
    )
    await db.execute(
        text("""
            SELECT id FROM cv_adaptations
            WHERE student_id=:uid
            ORDER BY id FOR UPDATE
        """),
        params,
    )

    # Coordinate workflow rows that cascade on user deletion so concurrent
    # writers cannot commit stale updates against a departing account.
    await db.execute(
        text("""
            SELECT id FROM applications
            WHERE student_id=:uid
            ORDER BY id FOR UPDATE
        """),
        params,
    )
    await db.execute(
        text("""
            SELECT id FROM interest_requests
            WHERE student_id=:uid OR owner_id=:uid
            ORDER BY id FOR UPDATE
        """),
        params,
    )
    await db.execute(
        text("""
            SELECT id FROM data_export_jobs
            WHERE user_id=:uid
            ORDER BY id FOR UPDATE
        """),
        params,
    )

    # Lock personal board/discovery records that cascade on deletion.
    # Posts and moderation reports are intentionally preserved (SET NULL).
    await db.execute(
        text("""
            SELECT post_id FROM post_votes
            WHERE voter_id=:uid
            ORDER BY post_id FOR UPDATE
        """),
        params,
    )
    await db.execute(
        text("""
            SELECT id FROM memberships
            WHERE user_id=:uid
            ORDER BY id FOR UPDATE
        """),
        params,
    )
    await db.execute(
        text("""
            SELECT opportunity_id FROM hidden_opportunities
            WHERE student_id=:uid
            ORDER BY opportunity_id FOR UPDATE
        """),
        params,
    )

    # Reuse the credit module's erasure preparation without weakening any checks.
    # Blocks on unsettled usage/reservations/runs/boosts/outbox, non-opaque keys,
    # non-zero balances, and identifying event keys; detaches credit_accounts.
    await prepare_credit_erasure(db, user_id)

    # Return only verified non-CV private storage obligations.
    obligations = await non_cv_collector(db, user_id)
    return _validate_non_cv_obligations(obligations)
