"""Adapt profile completion to the credits ledger in the profile transaction."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from app.credits.ledger import CreditError
from app.credits.service import CreditPolicyReader, CreditSettings, PostgresCredits

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class ProfileCreditReward:
    """A profile reward bound to the session that persists the profile."""

    session: AsyncSession
    credits: PostgresCredits
    policy_reader: CreditPolicyReader

    async def reward_profile(self, user_id: UUID) -> None:
        connection = await self.session.connection()
        raw = await connection.get_raw_connection()
        driver = raw.driver_connection
        if not driver.is_in_transaction():
            raise CreditError("Credit writes require an active caller transaction")
        parameters = await self.policy_reader.credit_parameters()
        policy = CreditSettings.model_validate(parameters, from_attributes=True)
        await self.credits.reward_profile(driver, policy=policy, user_id=user_id)


def profile_reward_factory(
    credits: PostgresCredits,
    *,
    policy_reader_for_session: Callable[[AsyncSession], CreditPolicyReader],
) -> Callable[[AsyncSession], Awaitable[ProfileCreditReward]]:
    """Bind a policy reader that uses the supplied session without opening a transaction."""

    async def bind(session: AsyncSession) -> ProfileCreditReward:
        # The runtime also builds this adapter for reads. Connect only on a qualifying write.
        return ProfileCreditReward(
            session=session, credits=credits, policy_reader=policy_reader_for_session(session)
        )

    return bind
