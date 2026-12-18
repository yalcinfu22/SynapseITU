"""Internal user directory for transaction-bound authorization checks."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from sqlalchemy import text

from app.auth.current_user import Role
from app.db import Database


@dataclass(frozen=True)
class DirectoryUser:
    id: UUID
    role: Role
    verified: bool
    suspended: bool


class UserDirectory(Protocol):
    async def get(self, user_id: UUID) -> DirectoryUser | None: ...


class SqlUserDirectory:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def get(self, user_id: UUID) -> DirectoryUser | None:
        """Read and lock the recipient in the caller's transaction."""
        session = self._database.session()
        result = await session.execute(
            text("""
                SELECT id, role, verified_at IS NOT NULL AS verified,
                       suspended_at IS NOT NULL AS suspended
                FROM users WHERE id = :user_id FOR NO KEY UPDATE
            """),
            {"user_id": user_id},
        )
        row = result.mappings().one_or_none()
        return DirectoryUser(**row) if row is not None else None


class InMemoryUserDirectory:
    """Directory for consumer tests that do not exercise database locking."""

    def __init__(self, users: Iterable[DirectoryUser] = ()) -> None:
        self._users = {user.id: user for user in users}

    async def get(self, user_id: UUID) -> DirectoryUser | None:
        return self._users.get(user_id)
