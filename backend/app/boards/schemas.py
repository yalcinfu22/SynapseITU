"""Request and response models of the board endpoints (the API contract)."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.boards.models import Board, Post, PostKind, Scope, Thread, ThreadKind, ThreadSummary

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)]


class ThreadCreate(BaseModel):
    """A question or a discussion (the two tabs of a board, FR-46)."""

    model_config = ConfigDict(extra="forbid")

    kind: ThreadKind
    title: Title
    body: Body


class ReplyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: Body


class BoardOut(BaseModel):
    id: UUID
    scope: Scope
    institution_id: UUID | None
    opportunity_id: UUID | None

    @classmethod
    def of(cls, board: Board) -> "BoardOut":
        return cls(
            id=board.id,
            scope=board.scope,
            institution_id=board.institution_id,
            opportunity_id=board.opportunity_id,
        )


class PostOut(BaseModel):
    id: UUID
    board_id: UUID
    kind: PostKind
    parent_id: UUID | None
    title: str | None
    body: str
    author_id: UUID | None  # None: the author deleted the account
    author_role: str  # FR-50
    question_state: str | None
    owner_answer: bool  # a reply by the opportunity's owner (FR-49)
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, post: Post, *, owner_answer: bool = False) -> "PostOut":
        return cls(
            id=post.id,
            board_id=post.board_id,
            kind=post.kind,
            parent_id=post.parent_id,
            title=post.title,
            body=post.body,
            author_id=post.author_id,
            author_role=post.author_role,
            question_state=post.question_state,
            owner_answer=owner_answer,
            created_at=post.created_at,
            updated_at=post.updated_at,
        )


class ThreadSummaryOut(BaseModel):
    thread: PostOut
    reply_count: int

    @classmethod
    def of(cls, summary: ThreadSummary) -> "ThreadSummaryOut":
        return cls(thread=PostOut.of(summary.thread), reply_count=summary.reply_count)


class ThreadList(BaseModel):
    items: list[ThreadSummaryOut]


class ThreadOut(BaseModel):
    thread: PostOut
    replies: list[PostOut]

    @classmethod
    def of(cls, thread: Thread) -> "ThreadOut":
        return cls(
            thread=PostOut.of(thread.thread),
            replies=[
                PostOut.of(r, owner_answer=r.id in thread.owner_answer_ids) for r in thread.replies
            ],
        )
