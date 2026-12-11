"""Admin decisions on delivery failures produced by WBS-1.2 (FR-04)."""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.admin.authorization import require_admin
from app.admin.models import AdminAuditEvent
from app.admin.storage import AdminStore
from app.auth.current_user import CurrentUser
from app.auth.storage import SqlAuthRepository
from app.auth.tokens import AccessTokenClaims
from app.auth.verification_store import VerificationStore
from app.db import AsyncSession
from app.errors import ApiError

logger = logging.getLogger(__name__)
type Decision = Literal["approve", "deny"]


@dataclass(frozen=True)
class PendingReview:
    id: UUID
    user_id: UUID
    requested_at: datetime


@dataclass(frozen=True)
class FailedDelivery:
    """Owner-provided snapshot of the current failed delivery for the locked request."""

    request: PendingReview
    mailbox: str = field(repr=False)
    attempts: int
    outcome: Literal["delivery_exhausted", "uncertain", "superseded"]


class VerificationQueue(Protocol):
    """Request storage and evidence are owned by WBS-1.2.

    Reads use only pending requests after known delivery failure and have no effects.
    Filter by the current failed dispatch and order by request ID ascending.
    Each method uses the caller's session and never commits or sends mail.
    """

    async def list_pending(
        self,
        db: AsyncSession,
        after: UUID | None,
        limit: int,
    ) -> list[PendingReview]: ...

    async def find_pending(self, db: AsyncSession, request_id: UUID) -> PendingReview | None: ...

    async def lock_failed_delivery(
        self,
        db: AsyncSession,
        request_id: UUID,
    ) -> FailedDelivery | None:
        """Called after the account is locked. Fence resends/decisions and attest the latest delivery."""
        ...

    async def record_decision(
        self,
        db: AsyncSession,
        request_id: UUID,
        decision: Decision,
        occurred_at: datetime,
    ) -> bool:
        """Change exactly one locked pending request, or report a conflict."""
        ...


def unavailable() -> ApiError:
    return ApiError(
        503, "verification_review_unavailable", "Manual verification is temporarily unavailable."
    )


def _conflict() -> ApiError:
    return ApiError(
        409, "verification_request_changed", "The request is no longer eligible for this decision."
    )


class ManualVerification(AdminStore):
    def __init__(self, db: AsyncSession, queue: VerificationQueue):
        super().__init__(db)
        self.queue = queue

    async def resolve(
        self,
        actor: CurrentUser,
        claims: AccessTokenClaims,
        request_id: UUID,
        decision: Decision,
    ) -> None:
        require_admin(actor)
        if claims.user_id != actor.id:
            raise ApiError(401, "not_authenticated", "Log in to continue.")
        try:
            async with self.db.begin():
                await self._resolve(actor, claims, request_id, decision)
            return
        except (OSError, SQLAlchemyError):
            logger.warning("Could not record manual verification decision")
        raise unavailable()

    async def _resolve(
        self,
        actor: CurrentUser,
        claims: AccessTokenClaims,
        request_id: UUID,
        decision: Decision,
    ) -> None:
        db = self.db
        await db.execute(text("SELECT pg_advisory_xact_lock(411, 22)"))
        if not await self._lock_active_admin(actor.id):
            raise ApiError(403, "forbidden", "Administrator access is required.")
        request = await self.queue.find_pending(db, request_id)
        if request is None or request.id != request_id or request.user_id == actor.id:
            raise _conflict()
        mailbox = await VerificationStore(db).pending_recipient(request.user_id)
        failure = await self.queue.lock_failed_delivery(db, request_id)
        if (
            not mailbox
            or failure is None
            or failure.request != request
            or failure.mailbox != mailbox
            or failure.attempts != 4
            or failure.outcome != "delivery_exhausted"
        ):
            raise _conflict()

        domain = mailbox.rpartition("@")[2]
        institution = await db.scalar(
            text("SELECT institution_id FROM institution_domains WHERE domain=:domain FOR SHARE"),
            {"domain": domain},
        )
        now = await db.scalar(text("SELECT clock_timestamp()"))
        live = (
            await SqlAuthRepository(db).identity(claims, now) if claims.expires_at > now else None
        )
        if live is None:
            raise ApiError(401, "not_authenticated", "Log in to continue.")
        require_admin(live[0])
        role = await db.scalar(text("SELECT role FROM users WHERE id=:id"), {"id": request.user_id})
        if institution is None or role not in {"student", "owner"}:
            raise _conflict()
        if not await self.queue.record_decision(db, request_id, decision, now):
            raise _conflict()
        if decision == "approve":
            applied = await db.scalar(
                text("""
                UPDATE users SET verified_at=:now, institution_id=:institution
                WHERE id=:id AND verified_at IS NULL AND suspended_at IS NULL
                RETURNING true
                """),
                {"id": request.user_id, "now": now, "institution": institution},
            )
            if applied is not True:
                raise _conflict()
        await self._append(
            AdminAuditEvent(
                admin_id=actor.id,
                action=f"verification.{decision}",
                target_type="verification_request",
                target_ref=str(request_id),
                occurred_at=now,
            )
        )
