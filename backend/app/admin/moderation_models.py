"""Admin projections and write intent for report moderation."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import ClassVar, Literal
from uuid import UUID

from app.admin.models import AdminAuditEvent

type Visibility = Literal["visible", "hidden", "removed"]
type ReportStatus = Literal["open", "resolved", "dismissed"]
type ReportTarget = Literal["post", "user"]
type ClosedStatus = Literal["resolved", "dismissed"]


@dataclass(frozen=True)
class ReportCursor:
    created_at: datetime
    id: UUID


@dataclass(frozen=True)
class ReportQueueItem:
    id: UUID
    created_at: datetime
    post_id: UUID | None
    target_user_id: UUID | None
    status: ReportStatus = "open"


@dataclass(frozen=True)
class PostContext:
    id: UUID
    board_id: UUID
    thread_id: UUID
    thread_title: str | None = field(repr=False)
    body: str = field(repr=False)
    visibility: Visibility


@dataclass(frozen=True)
class ModerationHistoryEntry:
    action: str
    report_id: UUID
    occurred_at: datetime


@dataclass(frozen=True)
class ReportDetails:
    report: ReportQueueItem
    status: ReportStatus
    reason: str = field(repr=False)
    subject_id: UUID | None
    post: PostContext | None = None
    author_history: tuple[ModerationHistoryEntry, ...] = ()
    resolved_at: datetime | None = None


@dataclass(frozen=True)
class ReportState:
    """Current state for resolution. No post text or report reason is needed."""

    status: ReportStatus
    post_id: UUID | None
    post_visibility: Visibility | None
    subject_id: UUID | None
    subject_suspended: bool


@dataclass(frozen=True)
class ModerationNotice:
    report_id: UUID
    recipient_id: UUID
    outcome: Literal["post_hidden", "user_warned"]
    topic: ClassVar[str] = "moderation.outcome"

    @property
    def event_key(self) -> str:
        return f"moderation:{self.report_id}"


@dataclass(frozen=True)
class ResolutionPlan:
    status: ClosedStatus
    audit: AdminAuditEvent
    post_visibility: Literal["hidden", "removed"] | None = None
    suspend_user_id: UUID | None = None
    notice: ModerationNotice | None = None


@dataclass(frozen=True)
class ModerationResult:
    report_id: UUID
    status: ClosedStatus
    resolved_at: datetime
