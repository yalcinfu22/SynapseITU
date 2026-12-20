"""Authorize question boosts and settle them inside the board transaction (FR-57/72)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from app.auth.current_user import CurrentUser
from app.boards.models import Post
from app.boards.repository import BoardRepository
from app.credits.board_events import bound_credits
from app.credits.ledger import CreditError, InsufficientCredits
from app.credits.service import Answer
from app.db import Database
from app.errors import ApiError


@dataclass(frozen=True)
class BoostStatus:
    question_id: UUID
    closed: bool
    held_credits: int
    balance: int
    minimum_boost: int


class QuestionBoosts:
    def __init__(self, database: Database, repository: BoardRepository) -> None:
        self.database = database
        self.repository = repository

    async def _owned_question(self, user: CurrentUser, question_id: UUID) -> Post:
        if user.suspended:
            raise ApiError(403, "account_suspended", "This account is suspended.")
        if not user.verified:
            raise ApiError(403, "not_verified", "Verify your e-mail address first.")
        question = await self.repository.get_post(question_id, for_update=True)
        if question is None or question.visibility != "visible":
            raise ApiError(404, "post_not_found", "This post does not exist.")
        if question.kind != "question":
            raise ApiError(409, "not_a_question", "Only questions can be boosted or closed.")
        if question.author_id != user.id:
            raise ApiError(403, "not_asker", "Only the asker can manage this question.")
        return question

    async def _status(self, question: Post, driver, credits, policy) -> BoostStatus:
        held = await driver.fetchval(
            "SELECT a.balance FROM credit_question_boosts AS q "
            "JOIN credit_accounts AS a ON a.key=q.escrow_key WHERE q.question_id=$1",
            question.id,
        )
        closed = (
            question.question_state == "closed"
            or await self.repository.accepted_answer(question.id) is not None
        )
        return BoostStatus(
            question.id,
            closed,
            held or 0,
            await credits.balance(str(question.author_id)),
            policy.minimum_question_boost,
        )

    async def status(self, user: CurrentUser, question_id: UUID) -> BoostStatus:
        async with self.database.transaction():
            question = await self._owned_question(user, question_id)
            return await self._status(question, *await bound_credits(self.database))

    async def boost(
        self, user: CurrentUser, question_id: UUID, request_id: UUID, amount: int
    ) -> BoostStatus:
        async with self.database.transaction():
            question = await self._owned_question(user, question_id)
            if question.question_state == "closed" or (
                await self.repository.accepted_answer(question.id) is not None
            ):
                raise ApiError(409, "question_closed", "This question is closed.")
            driver, credits, policy = await bound_credits(self.database)
            try:
                await credits.boost_question(
                    driver,
                    policy=policy,
                    question_id=question.id,
                    asker_id=user.id,
                    actor_id=user.id,
                    request_id=request_id,
                    amount=amount,
                )
            except InsufficientCredits as exc:
                raise ApiError(409, "insufficient_credits", "Not enough credits.") from exc
            except CreditError as exc:
                raise ApiError(
                    409, "boost_rejected", "The boost amount or request key was rejected."
                ) from exc
            return await self._status(question, driver, credits, policy)

    async def close(self, user: CurrentUser, question_id: UUID) -> BoostStatus:
        async with self.database.transaction():
            question = await self._owned_question(user, question_id)
            driver, credits, policy = await bound_credits(self.database)
            if question.question_state != "closed":
                if await self.repository.accepted_answer(question.id) is None:
                    # Board votes and replies lock the parent first; lock visible replies
                    # as well so concurrent moderation cannot change the winner mid-settlement.
                    eligible = []
                    for item in sorted(
                        await self.repository.list_replies(question.id), key=lambda p: p.id
                    ):
                        reply = await self.repository.get_post(item.id, for_update=True)
                        if (
                            reply is not None
                            and reply.visibility == "visible"
                            and reply.kind == "reply"
                            and reply.parent_id == question.id
                            and reply.author_id is not None
                            and reply.author_id != user.id
                        ):
                            eligible.append(reply)
                    upvotes = await self.repository.upvotes([reply.id for reply in eligible])
                    answers = [
                        Answer(reply.id, reply.author_id, reply.created_at, upvotes[reply.id])
                        for reply in eligible
                    ]
                    await credits.settle_question(
                        driver,
                        policy=policy,
                        question_id=question.id,
                        asker_id=user.id,
                        actor_id=user.id,
                        answers=answers,
                    )
                await self.repository.close_question(question.id, datetime.now(UTC))
                question.question_state = "closed"
            return await self._status(question, driver, credits, policy)
