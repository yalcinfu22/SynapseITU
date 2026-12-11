"""Persistence boundary for moderation (ADR-0003)."""

from collections.abc import Callable
from typing import Protocol
from uuid import UUID

from app.admin.moderation_models import (
    ReportCursor,
    ReportDetails,
    ReportQueueItem,
    ReportState,
    ReportStatus,
    ReportTarget,
    ResolutionPlan,
)

type PlanResolution = Callable[[ReportState | None], ResolutionPlan]

AUTHOR_HISTORY_LIMIT = 20


class ModerationWriteError(Exception):
    """A moderation write failed and the transaction was rolled back."""


class ModerationRepository(Protocol):
    async def list_reports(
        self,
        limit: int,
        after: ReportCursor | None,
        status: ReportStatus,
        target: ReportTarget | None,
    ) -> tuple[ReportQueueItem, ...]:
        """Return at most limit matching reports, ordered by (created_at, id) ascending.

        With a cursor, use a strict lower bound on that pair. Project only queue fields.
        """
        ...

    async def read_details(self, report_id: UUID) -> ReportDetails | None:
        """Return the reason, reported target, post and thread context, and author history.

        Return at most AUTHOR_HISTORY_LIMIT recent completed moderation actions for
        the subject, newest first with a stable tie break. Omit unrelated author data.
        """
        ...

    async def resolve(self, admin_id: UUID, report_id: UUID, plan: PlanResolution) -> None:
        """Apply a plan against locked current state and return only after commit.

        Protect actor, report and affected post/account state through commit. Recheck
        the actor is an active Admin before planning. Resolve the current recipient
        from the reported post or user, never from request input. Protect against
        stale, conflicting or duplicate resolutions, including across reports on
        the same target. For suspension follow user management's active-Admin
        invariant and signal UserChangeConflict for stale actors or Admin lockout.

        Invoke plan with the locked state (None on missing report). Propagate its
        rejections without writing. Apply only the selected change, set the report
        status and resolved_at, and append one audit event and the applicable durable
        notice in the same transaction. Use the audit instant for resolution and
        suspension timestamps. Update visibility without deleting the post.
        Do no external delivery here. Raise ModerationWriteError on known rollback.
        """
        ...
