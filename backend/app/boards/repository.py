"""Where boards and posts are stored (ADR-0003).

``SqlBoardRepository`` (``db_repository.py``) is the PostgreSQL version. It shares the
``Database`` transaction with the opportunity repository, so an opportunity's publication
and its board are saved together (WBS-14.7). ``InMemoryBoardRepository`` is for tests only.
"""

from collections.abc import AsyncIterator, Iterable, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from copy import deepcopy
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from app.boards.models import (
    Board,
    MemberLabel,
    Membership,
    Post,
    Report,
    ThreadKind,
    ThreadSummary,
)


class BoardRepository(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[None]: ...

    async def add_board_if_missing(self, board: Board) -> Board:
        """The board of ``board``'s scope target: the existing one, or ``board`` saved."""
        ...

    async def get_board(self, board_id: UUID) -> Board | None: ...

    async def find_board(
        self, *, institution_id: UUID | None = None, opportunity_id: UUID | None = None
    ) -> Board | None:
        """The general board without arguments, else the board of the institution or the
        opportunity."""
        ...

    async def institution_exists(self, institution_id: UUID) -> bool: ...

    async def add_post(self, post: Post) -> None: ...

    async def get_post(self, post_id: UUID, *, for_update: bool = False) -> Post | None:
        """``for_update`` locks the post until the transaction ends (accepting an answer)."""
        ...

    async def close_question(self, question_id: UUID, at: datetime) -> None: ...

    async def upvotes(self, post_ids: Sequence[UUID]) -> dict[UUID, int]: ...

    async def list_threads(
        self, board_id: UUID, kind: ThreadKind, *, limit: int, offset: int
    ) -> list[ThreadSummary]:
        """Visible threads, active boosts first by amount, then newest; with reply counts."""
        ...

    async def list_replies(self, thread_id: UUID) -> list[Post]:
        """Visible replies, oldest first."""
        ...

    # --- Votes (FR-48) ---

    async def get_vote(self, post_id: UUID, voter_id: UUID) -> int | None: ...

    async def set_vote(self, post_id: UUID, voter_id: UUID, value: int, at: datetime) -> None: ...

    async def delete_vote(self, post_id: UUID, voter_id: UUID) -> None: ...

    async def scores(self, post_ids: Sequence[UUID]) -> dict[UUID, int]:
        """Upvotes minus downvotes of each post (0 without votes)."""
        ...

    async def votes_of(self, voter_id: UUID, post_ids: Sequence[UUID]) -> dict[UUID, int]: ...

    # --- Accepted answers (FR-49) ---

    async def accepted_answer(self, question_id: UUID) -> UUID | None: ...

    async def add_accepted_answer(
        self, question_id: UUID, answer_id: UUID, at: datetime
    ) -> None: ...

    # --- Members (FR-50) ---

    async def add_membership(self, membership: Membership) -> None: ...

    async def member_labels(
        self,
        user_ids: Sequence[UUID],
        *,
        institution_id: UUID | None = None,
        opportunity_id: UUID | None = None,
        today: date,
    ) -> dict[UUID, MemberLabel]:
        """For users with a membership of the target that has started: current if one has no
        end or ends today or later, otherwise former."""
        ...

    # --- Reports (FR-51) ---

    async def has_open_report(self, reporter_id: UUID, post_id: UUID) -> bool: ...

    async def add_report(self, report: Report) -> bool:
        """Save it unless the reporter has an open report on the post; returns whether it was
        saved. The database's unique index decides, also for two reports at once."""
        ...


class InMemoryBoardRepository:
    """For tests. Keeps copies, as the database does."""

    def __init__(self, institutions: Iterable[UUID] = ()) -> None:
        self._institutions = set(institutions)
        self._boards: dict[UUID, Board] = {}
        self._posts: dict[UUID, Post] = {}
        self._votes: dict[tuple[UUID, UUID], int] = {}
        self._accepted: dict[UUID, UUID] = {}
        self._memberships: list[Membership] = []
        self.reports: list[Report] = []

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        yield

    async def add_board_if_missing(self, board: Board) -> Board:
        existing = await self.find_board(
            institution_id=board.institution_id, opportunity_id=board.opportunity_id
        )
        if existing is not None:
            return existing
        self._boards[board.id] = deepcopy(board)
        return deepcopy(board)

    async def get_board(self, board_id: UUID) -> Board | None:
        found = self._boards.get(board_id)
        return deepcopy(found) if found else None

    async def find_board(
        self, *, institution_id: UUID | None = None, opportunity_id: UUID | None = None
    ) -> Board | None:
        for board in self._boards.values():
            if (board.institution_id, board.opportunity_id) == (institution_id, opportunity_id):
                return deepcopy(board)
        return None

    async def institution_exists(self, institution_id: UUID) -> bool:
        return institution_id in self._institutions

    async def add_post(self, post: Post) -> None:
        self._posts[post.id] = deepcopy(post)

    async def get_post(self, post_id: UUID, *, for_update: bool = False) -> Post | None:
        found = self._posts.get(post_id)
        return deepcopy(found) if found else None

    async def close_question(self, question_id: UUID, at: datetime) -> None:
        question = self._posts[question_id]
        question.question_state = "closed"
        question.updated_at = at

    async def upvotes(self, post_ids: Sequence[UUID]) -> dict[UUID, int]:
        result = dict.fromkeys(post_ids, 0)
        for (post_id, _), value in self._votes.items():
            if post_id in result and value == 1:
                result[post_id] += 1
        return result

    async def list_threads(
        self, board_id: UUID, kind: ThreadKind, *, limit: int, offset: int
    ) -> list[ThreadSummary]:
        threads = [
            p
            for p in self._posts.values()
            if p.board_id == board_id and p.kind == kind and p.visibility == "visible"
        ]
        threads.sort(key=lambda p: (p.created_at, p.id), reverse=True)
        return [
            ThreadSummary(deepcopy(p), len(await self.list_replies(p.id)))
            for p in threads[offset : offset + limit]
        ]

    async def list_replies(self, thread_id: UUID) -> list[Post]:
        replies = [
            deepcopy(p)
            for p in self._posts.values()
            if p.parent_id == thread_id and p.visibility == "visible"
        ]
        return sorted(replies, key=lambda p: (p.created_at, p.id))

    async def get_vote(self, post_id: UUID, voter_id: UUID) -> int | None:
        return self._votes.get((post_id, voter_id))

    async def set_vote(self, post_id: UUID, voter_id: UUID, value: int, at: datetime) -> None:
        self._votes[(post_id, voter_id)] = value

    async def delete_vote(self, post_id: UUID, voter_id: UUID) -> None:
        self._votes.pop((post_id, voter_id), None)

    async def scores(self, post_ids: Sequence[UUID]) -> dict[UUID, int]:
        wanted = set(post_ids)
        result = dict.fromkeys(wanted, 0)
        for (post_id, _), value in self._votes.items():
            if post_id in wanted:
                result[post_id] += value
        return result

    async def votes_of(self, voter_id: UUID, post_ids: Sequence[UUID]) -> dict[UUID, int]:
        return {
            p: v for (p, voter), v in self._votes.items() if voter == voter_id and p in post_ids
        }

    async def accepted_answer(self, question_id: UUID) -> UUID | None:
        return self._accepted.get(question_id)

    async def add_accepted_answer(self, question_id: UUID, answer_id: UUID, at: datetime) -> None:
        self._accepted[question_id] = answer_id

    async def add_membership(self, membership: Membership) -> None:
        self._memberships.append(deepcopy(membership))

    async def member_labels(
        self,
        user_ids: Sequence[UUID],
        *,
        institution_id: UUID | None = None,
        opportunity_id: UUID | None = None,
        today: date,
    ) -> dict[UUID, MemberLabel]:
        labels: dict[UUID, MemberLabel] = {}
        for m in self._memberships:
            if (
                m.user_id not in user_ids
                or (m.institution_id, m.opportunity_id) != (institution_id, opportunity_id)
                or m.start_date > today
            ):
                continue
            if m.end_date is None or m.end_date >= today:
                labels[m.user_id] = "current_member"
            else:
                labels.setdefault(m.user_id, "former_member")
        return labels

    async def has_open_report(self, reporter_id: UUID, post_id: UUID) -> bool:
        return any(
            r.reporter_id == reporter_id and r.post_id == post_id and r.status == "open"
            for r in self.reports
        )

    async def add_report(self, report: Report) -> bool:
        if await self.has_open_report(report.reporter_id, report.post_id):
            return False
        self.reports.append(deepcopy(report))
        return True
