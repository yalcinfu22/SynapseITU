"""Credits policy, community rewards and boost settlement (FR-56 to FR-59)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.credits.allowance import AllowancePolicy
from app.credits.ledger import (
    CreditError,
    InactiveRewardIdentity,
    Transfer,
    escrow_account,
    post_transfer,
    user_account,
)

Reward = Literal["upvote", "acceptance", "profile", "verified_post"]


class CreditSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    answer_upvote_reward: int = Field(default=2, ge=0, le=2_147_483_647)
    accepted_answer_reward: int = Field(default=5, ge=0, le=2_147_483_647)
    profile_completion_reward: int = Field(default=10, ge=0, le=2_147_483_647)
    verified_user_post_reward: int = Field(default=1, ge=0, le=2_147_483_647)
    minimum_question_boost: int = Field(default=5, gt=0, le=2_147_483_647)
    monthly_limit: int = Field(default=10, ge=0, le=2_147_483_647)
    extra_cv_adaptor_run_cost: int = Field(default=10, ge=0, le=2_147_483_647)
    cv_adaptor_enabled: bool = True


@dataclass(frozen=True)
class Answer:
    id: UUID
    author_id: UUID
    created_at: datetime
    upvotes: int = 0


def boost_recipient(asker_id: UUID, answers: list[Answer]) -> Answer | None:
    return min(
        (answer for answer in answers if answer.author_id != asker_id),
        key=lambda answer: (-answer.upvotes, answer.created_at, answer.id),
        default=None,
    )


class CreditPolicyReader(Protocol):
    async def credit_parameters(self) -> object: ...


@asynccontextmanager
async def _credit_savepoint(connection) -> AsyncIterator[None]:
    """Keep credit writes inside the transaction that owns the source change."""
    if not connection.is_in_transaction():
        raise CreditError("Credit writes require an active caller transaction")
    async with connection.transaction():
        yield


async def _reward(
    connection, user_id: UUID, event_key: str, kind: Reward, policy: CreditSettings
) -> int:
    # Fence deletion even for an existing account and a zero-value reward, where
    # neither account creation nor a ledger transfer would lock the user row.
    if not await connection.fetchval("SELECT true FROM users WHERE id=$1 FOR KEY SHARE", user_id):
        raise InactiveRewardIdentity("Reward recipient is no longer active")
    account = await user_account(connection, user_id)
    amount = {
        "upvote": policy.answer_upvote_reward,
        "acceptance": policy.accepted_answer_reward,
        "profile": policy.profile_completion_reward,
        "verified_post": policy.verified_user_post_reward,
    }[kind]
    # Retain the original amount even if the admin changes the policy.
    await connection.execute(
        "INSERT INTO credit_reward_events (event_key, account_key, kind, amount) "
        "VALUES ($1, $2, $3, $4) ON CONFLICT (event_key) DO NOTHING",
        event_key,
        account,
        kind,
        amount,
    )
    saved = await connection.fetchrow(
        "SELECT account_key, kind, amount FROM credit_reward_events WHERE event_key = $1", event_key
    )
    if saved["account_key"] != account or saved["kind"] != kind:
        raise CreditError("The reward event key already belongs to another award")
    amount = saved["amount"]
    if amount:
        await post_transfer(connection, Transfer(event_key, kind, "treasury", account, amount))
    return amount


class PostgresCredits:
    """Uses a shared pool for reads and the caller's connection for community transactions."""

    def __init__(self, pool, policy_reader: CreditPolicyReader) -> None:
        self.pool = pool
        self.policy_reader = policy_reader

    async def settings(self) -> CreditSettings:
        parameters = await self.policy_reader.credit_parameters()
        return CreditSettings.model_validate(parameters, from_attributes=True)

    async def allowance_policy(self) -> AllowancePolicy:
        settings = await self.settings()
        return AllowancePolicy(
            settings.monthly_limit, settings.extra_cv_adaptor_run_cost, settings.cv_adaptor_enabled
        )

    async def balance(self, student_id: str) -> int:
        amount = await self.pool.fetchval(
            "SELECT balance FROM credit_accounts WHERE user_id = $1", UUID(student_id)
        )
        return amount or 0

    async def reward_upvote(
        self,
        connection,
        *,
        policy: CreditSettings,
        answer_id: UUID,
        voter_id: UUID,
        author_id: UUID,
    ) -> int:
        if voter_id == author_id:
            raise CreditError("Users cannot vote for their own answer")
        async with _credit_savepoint(connection):
            # The upvote key retains the voter ID even though the author receives
            # the credit. Hold both identities through the caller's transaction.
            if not await connection.fetchval(
                "SELECT true FROM users WHERE id=$1 FOR KEY SHARE", voter_id
            ):
                raise InactiveRewardIdentity("Reward voter is no longer active")
            return await _reward(
                connection, author_id, f"upvote:{answer_id}:{voter_id}", "upvote", policy
            )

    async def reward_profile(self, connection, *, policy: CreditSettings, user_id: UUID) -> int:
        """Call after the profiles module confirms completion."""
        async with _credit_savepoint(connection):
            return await _reward(connection, user_id, f"profile:{user_id}", "profile", policy)

    async def reward_post(
        self, connection, *, policy: CreditSettings, post_id: UUID, author_id: UUID, verified: bool
    ) -> int:
        if not verified:
            return 0
        async with _credit_savepoint(connection):
            return await _reward(
                connection, author_id, f"verified-post:{post_id}", "verified_post", policy
            )

    async def _question(self, connection, question_id: UUID, asker_id: UUID):
        key = await escrow_account(connection, f"question:{question_id}")
        await connection.execute(
            "INSERT INTO credit_question_boosts (question_id, asker_id, escrow_key) "
            "VALUES ($1, $2, $3) ON CONFLICT DO NOTHING",
            question_id,
            asker_id,
            key,
        )
        question = await connection.fetchrow(
            "SELECT * FROM credit_question_boosts WHERE question_id = $1 FOR UPDATE", question_id
        )
        if question["asker_id"] != asker_id:
            raise CreditError("Question owner does not match")
        return question

    async def boost_question(
        self,
        connection,
        *,
        policy: CreditSettings,
        question_id: UUID,
        asker_id: UUID,
        actor_id: UUID,
        request_id: UUID,
        amount: int,
    ) -> None:
        """Call with the authoritative owner from the locked community question."""
        if actor_id != asker_id:
            raise CreditError("Only the asker may boost their question")
        async with _credit_savepoint(connection):
            question = await self._question(connection, question_id, asker_id)
            account = await user_account(connection, asker_id)
            transfer = Transfer(
                f"boost:{question_id}:{request_id}",
                "boost",
                account,
                question["escrow_key"],
                amount,
            )
            already_posted = await connection.fetchval(
                "SELECT 1 FROM credit_transactions WHERE event_key = $1", transfer.event_key
            )
            if not already_posted:
                if question["closed"]:
                    raise CreditError("This question can no longer be boosted")
                minimum = (policy).minimum_question_boost
                if amount < minimum:
                    raise CreditError(f"Minimum boost is {minimum} credits")
            await post_transfer(connection, transfer)

    async def settle_question(
        self,
        connection,
        *,
        policy: CreditSettings,
        question_id: UUID,
        asker_id: UUID,
        actor_id: UUID,
        answers: list[Answer],
        accepted: Answer | None = None,
    ) -> None:
        """Settle the boost and acceptance reward in the community transaction."""
        if actor_id != asker_id:
            raise CreditError("Only the asker may close the question or accept an answer")
        if accepted is not None and (accepted not in answers or accepted.author_id == asker_id):
            raise CreditError("The accepted answer must belong to another user on this question")
        accepted_id = accepted.id if accepted else None
        async with _credit_savepoint(connection):
            question = await self._question(connection, question_id, asker_id)
            if question["closed"]:
                if question["accepted_answer_id"] != accepted_id:
                    raise CreditError("This question has already been settled")
                return
            winner = accepted or boost_recipient(asker_id, answers)
            escrow = question["escrow_key"]
            amount = await connection.fetchval(
                "SELECT balance FROM credit_accounts WHERE key = $1", escrow
            )
            recipient = winner.author_id if winner else asker_id
            if amount or accepted is not None:
                target = await user_account(connection, recipient)
                # Both payout and reward may post in this transaction.
                await connection.fetch(
                    "SELECT key FROM credit_accounts WHERE key = ANY($1::text[]) "
                    "ORDER BY key FOR UPDATE",
                    [escrow, target, "treasury"],
                )
            if amount:
                await post_transfer(
                    connection,
                    Transfer(f"boost-close:{question_id}", "boost_close", escrow, target, amount),
                )
            reward = 0
            if accepted is not None:
                reward = await _reward(
                    connection, accepted.author_id, f"accepted:{question_id}", "acceptance", policy
                )
            if winner and amount + reward:
                await connection.execute(
                    "INSERT INTO credit_notification_outbox "
                    "(event_key, recipient_id, question_id, amount, boost_payout_amount) "
                    "VALUES ($1, $2, $3, $4, $5)",
                    f"question-settled:{question_id}",
                    recipient,
                    question_id,
                    amount + reward,
                    amount,
                )
            await connection.execute(
                "UPDATE credit_question_boosts SET closed = true, accepted_answer_id = $2 "
                "WHERE question_id = $1",
                question_id,
                accepted_id,
            )
