"""Bind the profile reward to the profile's existing SQLAlchemy transaction."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin.models import SettingValue
from app.admin.service import SettingsReader
from app.credits.postgres_allowance import PostgresAllowance
from app.credits.profile_reward import ProfileCreditReward
from app.credits.service import PostgresCredits


class BoundSettings:
    """Read the established admin settings contract without opening another transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def read_settings(self, keys: Sequence[str]) -> dict[str, SettingValue]:
        statement = text("SELECT key, value FROM app_settings WHERE key IN :keys").bindparams(
            bindparam("keys", expanding=True)
        )
        rows = await self.session.execute(statement, {"keys": list(keys)})
        return dict(rows.tuples().all())


async def bind_profile_reward(session: AsyncSession) -> ProfileCreditReward:
    # This is the same driver connection whose caller owns the profile transaction.
    connection = await session.connection()
    raw = await connection.get_raw_connection()
    policy = SettingsReader(BoundSettings(session))
    credits = PostgresCredits(raw.driver_connection, policy)
    return ProfileCreditReward(session, credits, policy)


class SettingsSnapshots:
    """Read the current credit policy in a fresh bounded database session."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions

    async def read_settings(self, keys: Sequence[str]) -> dict[str, SettingValue]:
        async with self.sessions.begin() as session:
            return await BoundSettings(session).read_settings(keys)


class AllowanceQueries:
    """Run one allowance statement in a committed, bounded database transaction."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions

    async def fetchval(self, query: str, *args: Any) -> Any:
        async with self.sessions.begin() as session:
            # Ensure SQLAlchemy starts the driver transaction before raw SQL.
            await session.execute(text("SELECT 1"))
            connection = await session.connection()
            raw = await connection.get_raw_connection()
            return await raw.driver_connection.fetchval(query, *args)


def credit_options(sessions: async_sessionmaker[AsyncSession]) -> PostgresAllowance:
    reader = SettingsReader(SettingsSnapshots(sessions))
    queries = AllowanceQueries(sessions)
    credits = PostgresCredits(queries, reader)
    return PostgresAllowance(queries, credits.allowance_policy, credits.balance)
