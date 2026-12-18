"""Internal user status lookup for transaction-bound authorization checks."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text

from app.auth.current_user import Role
from app.db import Database


@dataclass(frozen=True)
class UserStatus:
    role: Role
    verified: bool
    suspended: bool


class UserDirectory:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def lookup(self, user_id: UUID, *, lock: bool = False) -> UserStatus | None:
        """Read in the caller's transaction, optionally locking the user until it ends."""
        session = self._database.session()
        query = """
            SELECT role, verified_at IS NOT NULL AS verified, suspended_at IS NOT NULL AS suspended
            FROM users WHERE id = :user_id
        """
        if lock:
            query += " FOR NO KEY UPDATE"
        result = await session.execute(text(query), {"user_id": user_id})
        row = result.mappings().one_or_none()
        if row is None:
            return None
        return UserStatus(role=row["role"], verified=row["verified"], suspended=row["suspended"])
