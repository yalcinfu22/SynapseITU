"""Connect verified board writes to credits inside the caller's transaction (FR-56)."""

from uuid import UUID

from app.admin.service import SettingsReader
from app.boards.models import Post, Report
from app.boards.repository import BoardRepository
from app.boards.service import BoardEvents, NoBoardEvents
from app.credits.ledger import CreditError, InactiveRewardIdentity
from app.credits.profile_runtime import BoundSettings
from app.credits.service import Answer, PostgresCredits
from app.db import Database
from app.errors import ApiError


async def bound_credits(database: Database):
    """Use current settings and ledger connection without opening another transaction."""
    session = database.session()
    reader = SettingsReader(BoundSettings(session))
    # The settings read also starts SQLAlchemy's lazy driver transaction.
    connection = await session.connection()
    raw = await connection.get_raw_connection()
    driver = raw.driver_connection
    credits = PostgresCredits(driver, reader)
    return driver, credits, await credits.settings()


class BoardCreditEvents:
    """Wrap other board events without opening a separate transaction.

    BoardService validates the actor and locks the relevant posts before invoking
    these hooks. The repository and this adapter must share the same Database.
    Any failed reward or downstream event rolls back the original board write.
    """

    def __init__(
        self,
        database: Database,
        repository: BoardRepository,
        *,
        downstream: BoardEvents | None = None,
    ) -> None:
        self.database = database
        self.repository = repository
        self.downstream = downstream if downstream is not None else NoBoardEvents()

    async def _bound(self):
        return await bound_credits(self.database)

    async def post_created(self, post: Post) -> None:
        if post.author_id is not None:
            driver, credits, policy = await self._bound()
            # BoardService only invokes this hook after a verified user posts.
            await credits.reward_post(
                driver, policy=policy, post_id=post.id, author_id=post.author_id, verified=True
            )
        await self.downstream.post_created(post)

    async def vote_changed(
        self, post: Post, voter_id: UUID, previous: int | None, current: int | None
    ) -> None:
        if (
            current == 1
            and previous != 1
            and post.kind == "reply"
            and post.parent_id is not None
            and post.author_id is not None
            and post.author_id != voter_id
        ):
            parent = await self.repository.get_post(post.parent_id)
            if parent is not None and parent.kind == "question":
                driver, credits, policy = await self._bound()
                # The ledger deduplicates the voter/answer pair across vote toggles.
                try:
                    await credits.reward_upvote(
                        driver,
                        policy=policy,
                        answer_id=post.id,
                        voter_id=voter_id,
                        author_id=post.author_id,
                    )
                except InactiveRewardIdentity as exc:
                    raise ApiError(
                        409,
                        "vote_reward_unavailable",
                        "The vote could not be completed because an account is unavailable.",
                    ) from exc
        await self.downstream.vote_changed(post, voter_id, previous, current)

    async def answer_accepted(self, question: Post, answer: Post) -> None:
        if question.author_id is None or answer.author_id is None:
            raise CreditError("An accepted answer must have an asker and an author")
        driver, credits, policy = await self._bound()
        selected = Answer(answer.id, answer.author_id, answer.created_at)
        # An explicitly selected eligible answer wins independently of its score.
        await credits.settle_question(
            driver,
            policy=policy,
            question_id=question.id,
            asker_id=question.author_id,
            actor_id=question.author_id,
            answers=[selected],
            accepted=selected,
        )
        await self.downstream.answer_accepted(question, answer)

    async def report_created(self, report: Report) -> None:
        await self.downstream.report_created(report)
