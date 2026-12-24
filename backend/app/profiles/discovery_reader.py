"""Owner-scoped profile interest reader proposed for Discovery."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.profiles.db_repository import SqlProfileRepository
from app.profiles.service import ProfileAccessDenied


class DiscoveryProfileReader:
    """Read only interests; verify the account in the same transaction."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def interests(self, student_id: str) -> tuple[str, ...]:
        user_id = UUID(student_id)
        async with self._sessions.begin() as session:
            repository = SqlProfileRepository(session)
            if not await repository.lock_student(user_id):
                raise ProfileAccessDenied("Student account is not eligible to access interests.")
            interests = await session.scalar(
                text("SELECT interests FROM student_profiles WHERE user_id = :user_id"),
                {"user_id": user_id},
            )
            if interests is None:
                return ()
            if type(interests) is not list or any(type(term) is not str for term in interests):
                raise ValueError("Invalid stored profile interests.")
            return tuple(interests)
