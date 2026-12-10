"""Adapt profile completion to the credits ledger in the profile transaction."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from app.credits.service import PostgresCredits

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class ProfileCreditReward:
    """A profile reward bound to the session that persists the profile."""

    session: AsyncSession
    credits: PostgresCredits

    async def reward_profile(self, user_id: UUID) -> None:
        policy = await self.credits.settings()
        connection = await self.session.connection()
        raw = await connection.get_raw_connection()
        await self.credits.reward_profile(raw.driver_connection, policy=policy, user_id=user_id)


def profile_reward_factory(
    credits: PostgresCredits,
) -> Callable[[AsyncSession], Awaitable[ProfileCreditReward]]:
    """Supply the profile runtime's asynchronous reward factory."""

    async def bind(session: AsyncSession) -> ProfileCreditReward:
        # The runtime also builds this adapter for reads. Connect only on a qualifying write.
        return ProfileCreditReward(session=session, credits=credits)

    return bind
