"""Boards and posts (schema of WBS-14.7, migration 003)."""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal
from uuid import UUID

Scope = Literal["general", "institution", "opportunity"]
PostKind = Literal["question", "discussion", "reply"]
ThreadKind = Literal["question", "discussion"]
Visibility = Literal["visible", "hidden", "removed"]
MemberLabel = Literal["current_member", "former_member"]
ReportStatus = Literal["open", "resolved", "dismissed"]


@dataclass
class Board:
    """One general board, one per institution and one per published opportunity (FR-46)."""

    id: UUID
    scope: Scope
    institution_id: UUID | None
    opportunity_id: UUID | None
    created_at: datetime


@dataclass
class Post:
    """A question or a discussion starts a thread; a reply belongs to one (one level)."""

    id: UUID
    board_id: UUID
    author_id: UUID | None  # None after the author's account is deleted (FR-09)
    author_role: str  # the author's role when posting (FR-50)
    parent_id: UUID | None
    kind: PostKind
    question_state: str | None  # "open" or "closed" for questions, None otherwise
    title: str | None  # None for replies
    body: str
    visibility: Visibility
    created_at: datetime
    updated_at: datetime

    @property
    def is_thread(self) -> bool:
        return self.parent_id is None


@dataclass
class ThreadSummary:
    thread: Post
    reply_count: int
    score: int = 0  # upvotes minus downvotes (FR-48)
    my_vote: int | None = None  # the reader's own vote on the thread, if logged in
    member_label: MemberLabel | None = None  # of the thread's author (FR-50)
    boost_credits: int = 0  # public active escrow, never the asker's balance


@dataclass
class Thread:
    """A question or discussion with its replies, and what readers see on each post."""

    thread: Post
    replies: list[Post]
    owner_answer_ids: set[UUID]  # replies by the opportunity's owner (FR-49)
    accepted_answer_id: UUID | None = None  # the asker's best answer (FR-49)
    scores: dict[UUID, int] = field(default_factory=dict)  # post -> score (FR-48)
    my_votes: dict[UUID, int] = field(default_factory=dict)  # post -> the reader's vote
    member_labels: dict[UUID, MemberLabel] = field(default_factory=dict)  # author (FR-50)


@dataclass
class Membership:
    """A user is or was a member of an institution or an opportunity (FR-50). Written by the
    modules that know it: accepted applications (WBS-6.1), imports and administration."""

    id: UUID
    user_id: UUID
    institution_id: UUID | None
    opportunity_id: UUID | None
    start_date: date
    end_date: date | None = None


@dataclass
class Report:
    """A report for the admin queue (FR-51, FR-11); the admin panel (WBS-2.2) resolves it."""

    id: UUID
    reporter_id: UUID | None
    post_id: UUID | None
    target_user_id: UUID | None
    reason: str
    status: ReportStatus
    created_at: datetime
    resolved_at: datetime | None = None
