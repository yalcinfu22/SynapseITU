"""The rules of the Questions & Discussions boards (WBS-9.1).

FR-46 anyone reads the boards; FR-47 verified users post questions, discussions and replies,
without an AI check; FR-48 one vote per user and post, never on one's own post; FR-49 only
the asker marks the best answer, and replies by the opportunity's owner are marked; FR-50 every
post shows its author's role and, for recorded members, a member label; FR-51 a verified user
reports a post once; FR-27 publishing an opportunity creates its board, in the same
transaction (``opportunity_published``).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Protocol
from uuid import UUID, uuid4

from app.auth.current_user import CurrentUser
from app.boards.models import (
    Board,
    Membership,
    Post,
    Report,
    Thread,
    ThreadKind,
    ThreadSummary,
)
from app.boards.repository import BoardRepository
from app.boards.schemas import AnswerAccept, ReplyCreate, ReportCreate, ThreadCreate, VoteCreate
from app.errors import ApiError
from app.opportunities.models import Opportunity


class OpportunityReader(Protocol):
    """What boards read from opportunities (WBS-5.1): the owner of an opportunity board."""

    async def get(self, user: CurrentUser | None, opportunity_id: UUID) -> Opportunity: ...


class BoardEvents(Protocol):
    """What other modules hear about, in the same transaction as the change: notifications
    (WBS-12.1: new answers) and credits (WBS-11.1: FR-56 post and upvote rewards, FR-57 boosts).
    The admin queue (WBS-2.2) reads the reports table itself."""

    async def post_created(self, post: Post) -> None: ...

    async def vote_changed(
        self, post: Post, voter_id: UUID, previous: int | None, current: int | None
    ) -> None:
        """``None`` means no vote: a new vote has ``previous`` None, a withdrawn one
        ``current`` None. Credits decide what a change is worth (WBS-14.7: confirm the
        vote-toggle reward policy)."""
        ...

    async def answer_accepted(self, question: Post, answer: Post) -> None: ...

    async def report_created(self, report: Report) -> None: ...


class NoBoardEvents:
    async def post_created(self, post: Post) -> None:
        return None

    async def vote_changed(self, post, voter_id, previous, current) -> None:
        return None

    async def answer_accepted(self, question: Post, answer: Post) -> None:
        return None

    async def report_created(self, report: Report) -> None:
        return None


@dataclass(frozen=True)
class VoteResult:
    post_id: UUID
    score: int
    my_vote: int | None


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

    # --- Members (FR-50): the boards module owns memberships (Design Spec, Section 2, R2) ---

    async def record_membership(self, user_id: UUID, opportunity_id: UUID, start: date) -> None:
        """MembershipRecorder (WBS-6.1): an accepted student becomes a current member of the
        opportunity, in the transaction of the acceptance."""
        async with self.repository.transaction():
            await self.repository.add_membership(
                Membership(
                    id=uuid4(),
                    user_id=user_id,
                    institution_id=None,
                    opportunity_id=opportunity_id,
                    start_date=start,
                )
            )

    # --- Reading (FR-46: anyone, without an account) ---

    async def list_threads(
        self,
        board_id: UUID,
        kind: ThreadKind,
        *,
        limit: int = 20,
        offset: int = 0,
        viewer: CurrentUser | None = None,
    ) -> list[ThreadSummary]:
        """With the score, the viewer's own vote and the author's member label of each thread,
        as the thread view shows them (review of #71)."""
        async with self.repository.transaction():
            board = await self._existing_board(board_id)
            summaries = await self.repository.list_threads(
                board_id, kind, limit=limit, offset=offset
            )
            ids = [s.thread.id for s in summaries]
            scores = await self.repository.scores(ids)
            my_votes = await self.repository.votes_of(viewer.id, ids) if viewer else {}
            labels = await self._member_labels(board, [s.thread for s in summaries])
        for summary in summaries:
            summary.score = scores[summary.thread.id]
            summary.my_vote = my_votes.get(summary.thread.id)
            if summary.thread.author_id is not None:
                summary.member_label = labels.get(summary.thread.author_id)
        return summaries

    async def get_thread(self, post_id: UUID, viewer: CurrentUser | None = None) -> Thread:
        """The thread that contains the post, so that a link to any post (also a reply, as
        the knowledge search of WBS-10.1 gives) opens it inside its thread. With a viewer,
        each post also shows the viewer's own vote."""
        async with self.repository.transaction():
            post = await self._visible_post(post_id)
            thread = post if post.is_thread else await self._visible_post(post.parent_id)
            board = await self._existing_board(thread.board_id)
            replies = await self.repository.list_replies(thread.id)
            ids = [thread.id, *(r.id for r in replies)]
            scores = await self.repository.scores(ids)
            my_votes = await self.repository.votes_of(viewer.id, ids) if viewer else {}
            accepted = await self.repository.accepted_answer(thread.id)
            labels = await self._member_labels(board, [thread, *replies])
        return Thread(
            thread,
            replies,
            await self._owner_answers(board, replies),
            accepted_answer_id=accepted if accepted in ids else None,  # a hidden answer: none
            scores=scores,
            my_votes=my_votes,
            member_labels=labels,
        )

    async def _member_labels(self, board: Board, posts: list[Post]):
        """Only on institution and opportunity boards, for recorded members (FR-50)."""
        authors = list({p.author_id for p in posts if p.author_id is not None})
        if board.scope == "general" or not authors:
            return {}
        return await self.repository.member_labels(
            authors,
            institution_id=board.institution_id,
            opportunity_id=board.opportunity_id,
            today=self.clock().date(),
        )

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
            thread = await self._visible_post(thread_id, for_update=True)
            if not thread.is_thread:
                raise ApiError(
                    409, "invalid_parent", "Reply to the question or discussion, not to a reply."
                )
            if thread.kind == "question" and thread.question_state == "closed":
                raise ApiError(409, "question_closed", "This question is closed.")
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

    # --- Votes (FR-48) ---

    async def vote(self, user: CurrentUser, post_id: UUID, data: VoteCreate) -> VoteResult:
        """The same vote again withdraws it; the other value changes it."""
        self._check_can_post(user)
        async with self.repository.transaction():
            # The post is locked: two votes on it run one after the other, so each one reads
            # the vote that the one before left (review of #71). Its thread is locked too, so
            # a moderator hiding the thread and a vote run one after the other.
            post = await self._reachable_post(post_id, for_update=True)
            if post.author_id == user.id:
                raise ApiError(403, "self_vote", "You cannot vote on your own post.")
            previous = await self.repository.get_vote(post.id, user.id)
            if previous == data.value:
                await self.repository.delete_vote(post.id, user.id)
                current = None
            else:
                await self.repository.set_vote(post.id, user.id, data.value, self.clock())
                current = data.value
            await self.events.vote_changed(post, user.id, previous, current)
            score = (await self.repository.scores([post.id]))[post.id]
        return VoteResult(post.id, score, current)

    # --- Best answer (FR-49) ---

    async def accept_answer(
        self, user: CurrentUser, question_id: UUID, data: AnswerAccept
    ) -> tuple[Post, Post]:
        """Only the asker, once, and only a reply by someone else to this question (data
        contract of WBS-14.7). The question is locked, so two acceptances cannot both pass."""
        self._check_can_post(user)
        async with self.repository.transaction():
            question = await self._visible_post(question_id, for_update=True)
            if question.kind != "question":
                raise ApiError(409, "not_a_question", "Only a question has a best answer.")
            if question.author_id != user.id:
                raise ApiError(403, "not_asker", "Only the person who asked can choose.")
            if await self.repository.accepted_answer(question.id) is not None:
                raise ApiError(
                    409, "answer_already_accepted", "This question already has a best answer."
                )
            if question.question_state == "closed":
                raise ApiError(409, "question_closed", "This question is closed.")
            # Locked after the question (the order of every board write: thread, then reply),
            # so the answer cannot be hidden or lose its author while it is accepted.
            answer = await self._visible_post(data.answer_id, for_update=True)
            if answer.parent_id != question.id:
                raise ApiError(409, "not_an_answer", "This post is not a reply to the question.")
            if answer.author_id == user.id:
                raise ApiError(409, "own_answer", "You cannot choose your own reply.")
            if answer.author_id is None:
                # Its author deleted their account (FR-09): the reply stays, anonymous, but
                # nobody could receive the acceptance reward or a boost (FR-56, FR-57).
                raise ApiError(
                    409,
                    "answer_author_deleted",
                    "The author of this reply has deleted their account; choose another reply.",
                )
            await self.repository.add_accepted_answer(question.id, answer.id, self.clock())
            await self.events.answer_accepted(question, answer)
            await self.repository.close_question(question.id, self.clock())
            question.question_state = "closed"
        return question, answer

    # --- Reports (FR-51) ---

    async def report(self, user: CurrentUser, post_id: UUID, data: ReportCreate) -> Report:
        """Verified users only (N-03); one open report per reporter and post."""
        self._check_can_post(user)
        async with self.repository.transaction():
            post = await self._reachable_post(post_id)
            report = Report(
                id=uuid4(),
                reporter_id=user.id,
                post_id=post.id,
                target_user_id=None,
                reason=data.reason,
                status="open",
                created_at=self.clock(),
            )
            # The unique index decides, also when two reports arrive at once (review of #71).
            if not await self.repository.add_report(report):
                raise ApiError(409, "already_reported", "You have already reported this post.")
            await self.events.report_created(report)
        return report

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

    async def _reachable_post(self, post_id: UUID, *, for_update: bool = False) -> Post:
        """A post that anyone can see on the board: visible, and in a visible thread (a reply
        under a hidden question is not shown, so it cannot be voted on or reported either;
        review of #71). ``for_update`` locks the thread first, then the reply."""
        post = await self._visible_post(post_id)  # the parent of a post never changes
        if not post.is_thread:
            await self._visible_post(post.parent_id, for_update=for_update)
        if for_update:
            post = await self._visible_post(post_id, for_update=True)  # read again, locked
        return post

    async def _visible_post(self, post_id: UUID | None, *, for_update: bool = False) -> Post:
        post = await self.repository.get_post(post_id, for_update=for_update) if post_id else None
        if post is None or post.visibility != "visible":
            raise ApiError(404, "post_not_found", "This post does not exist.")
        return post


def _board_not_found() -> ApiError:
    return ApiError(404, "board_not_found", "This board does not exist.")
