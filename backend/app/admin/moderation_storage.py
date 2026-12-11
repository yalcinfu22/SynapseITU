"""PostgreSQL moderation over the boards schema in PRs #70 and #71."""

from typing import Protocol
from uuid import UUID

from sqlalchemy import text

from app.admin.authorization import require_admin
from app.admin.moderation_models import (
    ModerationHistoryEntry,
    PostContext,
    ReportCursor,
    ReportDetails,
    ReportQueueItem,
    ReportState,
    ReportStatus,
    ReportTarget,
)
from app.admin.moderation_repository import (
    AUTHOR_HISTORY_LIMIT,
    ModerationWriteError,
    PlanResolution,
)
from app.admin.storage import AdminStore
from app.admin.user_repository import UserChangeConflict
from app.auth.storage import SqlAuthRepository
from app.auth.tokens import AccessTokenClaims
from app.db import AsyncSession
from app.errors import ApiError
from app.notifications.events import ModerationEvent


class EnqueueNotification(Protocol):
    """Durable notification writer supplied by the outbox owner. It joins the caller's transaction."""

    async def __call__(self, db: AsyncSession, topic: str, payload: str | bytes) -> None: ...


class PostgresModeration(AdminStore):
    def __init__(
        self,
        db: AsyncSession,
        claims: AccessTokenClaims | None = None,
        enqueue_notification: EnqueueNotification | None = None,
    ) -> None:
        super().__init__(db)
        self._claims = claims
        self._enqueue_notification = enqueue_notification

    async def list_reports(
        self,
        limit: int,
        after: ReportCursor | None,
        status: ReportStatus,
        target: ReportTarget | None,
    ) -> tuple[ReportQueueItem, ...]:
        where = ["status=:status"]
        params: dict[str, object] = {"limit": limit, "status": status}
        if after is not None:
            where.append("(created_at,id) > (:created_at,:id)")
            params.update(created_at=after.created_at, id=after.id)
        if target == "post":
            where.append("post_id IS NOT NULL")
        if target == "user":
            where.append("target_user_id IS NOT NULL")
        predicate = " AND ".join(where)
        async with self._transaction():
            rows = await self.db.execute(
                text(f"""
                SELECT id, created_at, post_id, target_user_id, status FROM reports
                WHERE {predicate} ORDER BY created_at, id LIMIT :limit
                """),
                params,
            )
            return tuple(ReportQueueItem(**row) for row in rows.mappings())

    async def read_details(self, report_id: UUID) -> ReportDetails | None:
        async with self._transaction():
            rows = await self.db.execute(
                text("""
                SELECT r.id, r.created_at, r.post_id, r.target_user_id, r.status, r.resolved_at, r.reason,
                       COALESCE(r.target_user_id, p.author_id) AS subject_id,
                       p.board_id, COALESCE(p.parent_id, p.id) AS thread_id,
                       CASE WHEN p.parent_id IS NULL THEN p.title ELSE thread.title END AS thread_title,
                       p.body, p.visibility
                FROM reports AS r
                LEFT JOIN posts AS p ON p.id=r.post_id
                LEFT JOIN posts AS thread ON thread.id=p.parent_id
                WHERE r.id=:id
                """),
                {"id": report_id},
            )
            if (row := rows.mappings().one_or_none()) is None:
                return None
            post = (
                PostContext(
                    row.post_id,
                    row.board_id,
                    row.thread_id,
                    row.thread_title,
                    row.body,
                    row.visibility,
                )
                if row.board_id is not None
                else None
            )
            history = ()
            if row.subject_id is not None:
                history_rows = await self.db.execute(
                    text("""
                    SELECT a.action, r.id AS report_id, a.occurred_at
                    FROM admin_audit_events AS a
                    JOIN reports AS r ON r.id::text=a.target_ref
                    LEFT JOIN posts AS p ON p.id=r.post_id
                    WHERE a.target_type='report' AND a.action LIKE 'moderation.%'
                        AND (r.target_user_id=:subject OR p.author_id=:subject)
                    ORDER BY a.occurred_at DESC, a.id DESC LIMIT :limit
                    """),
                    {"subject": row.subject_id, "limit": AUTHOR_HISTORY_LIMIT},
                )
                history = tuple(
                    ModerationHistoryEntry(**entry) for entry in history_rows.mappings()
                )
            return ReportDetails(
                ReportQueueItem(
                    row.id, row.created_at, row.post_id, row.target_user_id, row.status
                ),
                row.status,
                row.reason,
                row.subject_id,
                post,
                history,
                row.resolved_at,
            )

    async def resolve(self, admin_id: UUID, report_id: UUID, plan: PlanResolution) -> None:
        async with self._transaction(ModerationWriteError):
            # Membership writers acquire this before users; FK readers may take KEY SHARE.
            await self.db.execute(text("SELECT pg_advisory_xact_lock(411, 22)"))
            active = await self.db.scalar(
                text(
                    "SELECT role='admin' AND suspended_at IS NULL FROM users WHERE id=:id FOR NO KEY UPDATE"
                ),
                {"id": admin_id},
            )
            if active is not True:
                raise UserChangeConflict("actor_inactive")
            report_rows = await self.db.execute(
                text(
                    "SELECT status, post_id, target_user_id FROM reports WHERE id=:id FOR NO KEY UPDATE"
                ),
                {"id": report_id},
            )
            report = report_rows.mappings().one_or_none()
            post = subject = None
            if report is not None and report.status == "open":
                if report.post_id is not None:
                    post_rows = await self.db.execute(
                        text(
                            "SELECT visibility, author_id FROM posts WHERE id=:id FOR NO KEY UPDATE"
                        ),
                        {"id": report.post_id},
                    )
                    post = post_rows.mappings().one_or_none()
                subject_id = post.author_id if post is not None else report.target_user_id
                if subject_id is not None:
                    subject_rows = await self.db.execute(
                        text(
                            "SELECT id, role, suspended_at FROM users WHERE id=:id FOR NO KEY UPDATE"
                        ),
                        {"id": subject_id},
                    )
                    subject = subject_rows.mappings().one_or_none()
            # A refresh, reset or other credential operation might have won before
            # we acquired the actor lock, or the token might have expired while waiting.
            now = await self.db.scalar(text("SELECT clock_timestamp()"))
            auth = SqlAuthRepository(self.db)
            claims = self._claims
            identity = (
                await auth.identity(claims, now)
                if claims is not None and claims.user_id == admin_id and claims.expires_at > now
                else None
            )
            if identity is None:
                raise ApiError(401, "not_authenticated", "Log in to continue.")
            require_admin(identity[0])
            state = (
                None
                if report is None
                else ReportState(
                    report.status,
                    report.post_id,
                    post.visibility if post else None,
                    subject.id if subject else None,
                    bool(subject and subject.suspended_at),
                )
            )
            resolution = plan(state)
            if resolution.post_visibility is not None:
                await self.db.execute(
                    text("UPDATE posts SET visibility=:visibility, updated_at=:at WHERE id=:id"),
                    {
                        "id": report.post_id,
                        "visibility": resolution.post_visibility,
                        "at": resolution.audit.occurred_at,
                    },
                )
            if resolution.suspend_user_id is not None:
                if subject.role == "admin":
                    await self._ensure_active_admin_remains(subject.id)
                await auth.revoke_account_credentials(subject.id, resolution.audit.occurred_at)
                await self.db.execute(
                    text("UPDATE users SET suspended_at=:at WHERE id=:id"),
                    {"id": subject.id, "at": resolution.audit.occurred_at},
                )
            await self.db.execute(
                text("UPDATE reports SET status=:status,resolved_at=:at WHERE id=:id"),
                {"id": report_id, "status": resolution.status, "at": resolution.audit.occurred_at},
            )
            await self._append(resolution.audit)
            if (notice := resolution.notice) is not None:
                if self._enqueue_notification is None:
                    raise ApiError(
                        503, "not_configured", "Notification delivery is not configured."
                    )
                payload = ModerationEvent(
                    report_id=notice.report_id,
                    recipient_id=notice.recipient_id,
                    outcome=notice.outcome,
                )
                await self._enqueue_notification(self.db, notice.topic, payload.model_dump_json())
