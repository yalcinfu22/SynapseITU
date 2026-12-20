"""Request and response models of the board endpoints (the API contract)."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.boards.models import (
    Board,
    MemberLabel,
    Post,
    PostKind,
    Report,
    ReportStatus,
    Scope,
    Thread,
    ThreadKind,
    ThreadSummary,
)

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


class VoteCreate(BaseModel):
    """+1 or -1. The same value again withdraws the vote; the other value changes it (FR-48)."""

    model_config = ConfigDict(extra="forbid")

    value: Literal[1, -1]


class AnswerAccept(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer_id: UUID


class ReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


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
    accepted: bool  # the asker's best answer (FR-49)
    score: int  # upvotes minus downvotes (FR-48)
    my_vote: int | None  # the reader's own vote, if logged in
    member_label: MemberLabel | None  # a recorded current or former member (FR-50)
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(
        cls,
        post: Post,
        *,
        owner_answer: bool = False,
        accepted: bool = False,
        score: int = 0,
        my_vote: int | None = None,
        member_label: MemberLabel | None = None,
    ) -> "PostOut":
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
            accepted=accepted,
            score=score,
            my_vote=my_vote,
            member_label=member_label,
            created_at=post.created_at,
            updated_at=post.updated_at,
        )


class ThreadSummaryOut(BaseModel):
    thread: PostOut
    reply_count: int
    boost_credits: int = 0

    @classmethod
    def of(cls, summary: ThreadSummary) -> "ThreadSummaryOut":
        return cls(
            thread=PostOut.of(
                summary.thread,
                score=summary.score,
                my_vote=summary.my_vote,
                member_label=summary.member_label,
            ),
            reply_count=summary.reply_count,
            boost_credits=summary.boost_credits,
        )


class ThreadList(BaseModel):
    items: list[ThreadSummaryOut]


class ThreadOut(BaseModel):
    thread: PostOut
    replies: list[PostOut]

    @classmethod
    def of(cls, thread: Thread) -> "ThreadOut":
        def out(post: Post) -> PostOut:
            return PostOut.of(
                post,
                owner_answer=post.id in thread.owner_answer_ids,
                accepted=post.id == thread.accepted_answer_id,
                score=thread.scores.get(post.id, 0),
                my_vote=thread.my_votes.get(post.id),
                member_label=thread.member_labels.get(post.author_id) if post.author_id else None,
            )

        return cls(thread=out(thread.thread), replies=[out(r) for r in thread.replies])


class VoteOut(BaseModel):
    post_id: UUID
    score: int
    my_vote: int | None  # None: the vote was withdrawn


class AcceptedAnswerOut(BaseModel):
    question_id: UUID
    answer_id: UUID


class ReportOut(BaseModel):
    id: UUID
    post_id: UUID | None
    reason: str
    status: ReportStatus
    created_at: datetime

    @classmethod
    def of(cls, report: Report) -> "ReportOut":
        return cls(
            id=report.id,
            post_id=report.post_id,
            reason=report.reason,
            status=report.status,
            created_at=report.created_at,
        )
