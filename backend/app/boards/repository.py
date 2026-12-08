"""Where boards and posts are stored (ADR-0003).

``SqlBoardRepository`` (``db_repository.py``) is the PostgreSQL version. It shares the
``Database`` transaction with the opportunity repository, so an opportunity's publication
and its board are saved together (WBS-14.7). ``InMemoryBoardRepository`` is for tests only.
"""

from collections.abc import AsyncIterator, Iterable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from copy import deepcopy
from typing import Protocol
from uuid import UUID

from app.boards.models import Board, Post, ThreadKind, ThreadSummary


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

    async def get_post(self, post_id: UUID) -> Post | None: ...

    async def list_threads(
        self, board_id: UUID, kind: ThreadKind, *, limit: int, offset: int
    ) -> list[ThreadSummary]:
        """Visible threads of one tab, newest first, with their visible reply counts."""
        ...

    async def list_replies(self, thread_id: UUID) -> list[Post]:
        """Visible replies, oldest first."""
        ...


class InMemoryBoardRepository:
    """For tests. Keeps copies, as the database does."""

    def __init__(self, institutions: Iterable[UUID] = ()) -> None:
        self._institutions = set(institutions)
        self._boards: dict[UUID, Board] = {}
        self._posts: dict[UUID, Post] = {}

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

    async def get_post(self, post_id: UUID) -> Post | None:
        found = self._posts.get(post_id)
        return deepcopy(found) if found else None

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
