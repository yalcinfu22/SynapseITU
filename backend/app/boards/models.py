"""Boards and posts (schema of WBS-14.7, migration 003)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

Scope = Literal["general", "institution", "opportunity"]
PostKind = Literal["question", "discussion", "reply"]
ThreadKind = Literal["question", "discussion"]
Visibility = Literal["visible", "hidden", "removed"]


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


@dataclass
class Thread:
    thread: Post
    replies: list[Post]
    owner_answer_ids: set[UUID]  # replies by the opportunity's owner (FR-49)
