"""The rules of the Questions & Discussions boards (WBS-9.1).

FR-46 anyone reads the boards; FR-47 verified users post questions, discussions and replies,
without an AI check; FR-50 every post shows its author's role; FR-49 replies by the
opportunity's owner are marked; FR-27 publishing an opportunity creates its board, in the
same transaction (``opportunity_published``).

Votes, best answers, member labels and reports come in the next part of WBS-9.1.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from app.auth.current_user import CurrentUser
from app.boards.models import Board, Post, Thread, ThreadKind, ThreadSummary
from app.boards.repository import BoardRepository
from app.boards.schemas import ReplyCreate, ThreadCreate
from app.errors import ApiError
from app.opportunities.models import Opportunity


class OpportunityReader(Protocol):
    """What boards read from opportunities (WBS-5.1): the owner of an opportunity board."""

    async def get(self, user: CurrentUser | None, opportunity_id: UUID) -> Opportunity: ...


class BoardEvents(Protocol):
    """What other modules hear about: notifications (WBS-12.1) and credits (WBS-11.1)."""

    async def post_created(self, post: Post) -> None: ...


class NoBoardEvents:
    async def post_created(self, post: Post) -> None:
        return None


def _utc_now() -> datetime:
    return datetime.now(UTC)


class BoardService:
    def __init__(
        self,
        repository: BoardRepository,
        *,
        opportunities: OpportunityReader | None = None,
        events: BoardEvents | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.repository = repository
        # Set after construction when the opportunity service needs this service as its
        # OpportunityEvents (app/main.py): each refers to the other.
        self.opportunities = opportunities
        self.events = events or NoBoardEvents()
        self.clock = clock

    # --- Boards (FR-46, FR-27) ---

    async def general_board(self) -> Board:
        async with self.repository.transaction():
            return await self.repository.add_board_if_missing(self._board("general"))

    async def institution_board(self, institution_id: UUID) -> Board:
        """Institutions that existed before migration 003 got their board there; a newer
        institution gets it the first time someone opens it."""
        async with self.repository.transaction():
            if not await self.repository.institution_exists(institution_id):
                raise _board_not_found()
            return await self.repository.add_board_if_missing(
                self._board("institution", institution_id=institution_id)
            )

    async def opportunity_board(self, opportunity_id: UUID) -> Board:
        """Only a published opportunity has a board; a draft's board does not exist."""
        async with self.repository.transaction():
            board = await self.repository.find_board(opportunity_id=opportunity_id)
            if board is None:
                raise _board_not_found()
            return board

    async def opportunity_published(self, opportunity: Opportunity) -> None:
        """OpportunityEvents (WBS-5.1): runs inside the transaction of the publication, so the
        opportunity is open only together with its board (FR-27, WBS-14.7)."""
        async with self.repository.transaction():
            await self.repository.add_board_if_missing(
                self._board("opportunity", opportunity_id=opportunity.id)
            )

    def _board(self, scope, *, institution_id=None, opportunity_id=None) -> Board:
        return Board(
            id=uuid4(),
            scope=scope,
            institution_id=institution_id,
            opportunity_id=opportunity_id,
            created_at=self.clock(),
        )

    # --- Reading (FR-46: anyone, without an account) ---

    async def list_threads(
        self, board_id: UUID, kind: ThreadKind, *, limit: int = 20, offset: int = 0
    ) -> list[ThreadSummary]:
        async with self.repository.transaction():
            await self._existing_board(board_id)
            return await self.repository.list_threads(board_id, kind, limit=limit, offset=offset)

    async def get_thread(self, post_id: UUID) -> Thread:
        """The thread that contains the post, so that a link to any post (also a reply, as
        the knowledge search of WBS-10.1 gives) opens it inside its thread."""
        async with self.repository.transaction():
            post = await self._visible_post(post_id)
            thread = post if post.is_thread else await self._visible_post(post.parent_id)
            board = await self._existing_board(thread.board_id)
            replies = await self.repository.list_replies(thread.id)
        return Thread(thread, replies, await self._owner_answers(board, replies))

    async def is_owner_answer(self, reply: Post) -> bool:
        """Whether a reply is by the owner of its board's opportunity (FR-49), with the same
        rule as the thread view, so a new reply's response shows it too (review of #70)."""
        if reply.is_thread:
            return False
        async with self.repository.transaction():
            board = await self._existing_board(reply.board_id)
        return reply.id in await self._owner_answers(board, [reply])

    async def _owner_answers(self, board: Board, replies: list[Post]) -> set[UUID]:
        """Replies by the owner of the board's opportunity (FR-49)."""
        if board.scope != "opportunity" or self.opportunities is None or not replies:
            return set()
        opportunity = await self.opportunities.get(None, board.opportunity_id)
        if opportunity.owner_id is None:
            return set()
        return {r.id for r in replies if r.author_id == opportunity.owner_id}

    # --- Posting (FR-47: verified users, no AI check) ---

    async def create_thread(self, user: CurrentUser, board_id: UUID, data: ThreadCreate) -> Post:
        self._check_can_post(user)
        async with self.repository.transaction():
            await self._existing_board(board_id)
            post = self._post(
                user,
                board_id=board_id,
                kind=data.kind,
                title=data.title,
                body=data.body,
                question_state="open" if data.kind == "question" else None,
            )
            await self.repository.add_post(post)
            await self.events.post_created(post)
        return post

    async def reply(self, user: CurrentUser, thread_id: UUID, data: ReplyCreate) -> Post:
        self._check_can_post(user)
        async with self.repository.transaction():
            thread = await self._visible_post(thread_id)
            if not thread.is_thread:
                raise ApiError(
                    409, "invalid_parent", "Reply to the question or discussion, not to a reply."
                )
            post = self._post(
                user, board_id=thread.board_id, kind="reply", parent_id=thread.id, body=data.body
            )
            await self.repository.add_post(post)
            await self.events.post_created(post)
        return post

    async def reply_with_owner_answer(
        self, user: CurrentUser, thread_id: UUID, data: ReplyCreate
    ) -> tuple[Post, bool]:
        """``reply`` and whether it is an owner answer, in ONE transaction: if the lookup
        fails, the reply is not saved either, so the client's retry cannot duplicate a reply
        it was told had failed (review of #70)."""
        async with self.repository.transaction():
            post = await self.reply(user, thread_id, data)
            return post, await self.is_owner_answer(post)

    def _post(self, user: CurrentUser, **fields) -> Post:
        now = self.clock()
        return Post(
            id=uuid4(),
            author_id=user.id,
            author_role=user.role,
            visibility="visible",
            created_at=now,
            updated_at=now,
            **{"parent_id": None, "question_state": None, "title": None, **fields},
        )

    # --- Checks ---

    def _check_can_post(self, user: CurrentUser) -> None:
        if user.suspended:
            raise ApiError(403, "account_suspended", "This account is suspended.")
        if not user.verified:
            raise ApiError(403, "not_verified", "Verify your institutional e-mail to post.")

    async def _existing_board(self, board_id: UUID) -> Board:
        board = await self.repository.get_board(board_id)
        if board is None:
            raise _board_not_found()
        return board

    async def _visible_post(self, post_id: UUID | None) -> Post:
        post = await self.repository.get_post(post_id) if post_id else None
        if post is None or post.visibility != "visible":
            raise ApiError(404, "post_not_found", "This post does not exist.")
        return post


def _board_not_found() -> ApiError:
    return ApiError(404, "board_not_found", "This board does not exist.")
