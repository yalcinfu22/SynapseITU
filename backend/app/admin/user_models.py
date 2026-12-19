"""Limited user-management projection and list criteria (FR-10)."""

from dataclasses import dataclass, field
from uuid import UUID

from app.auth.current_user import Role

MAX_USER_PAGE_SIZE = 100
MAX_USER_SEARCH_LENGTH = 254


@dataclass(frozen=True)
class ManagedUser:
    id: UUID
    name: str = field(repr=False)
    email: str = field(repr=False)
    role: Role
    verified: bool
    suspended: bool


@dataclass(frozen=True)
class UserQuery:
    search: str | None = field(default=None, repr=False)
    role: Role | None = None
    verified: bool | None = None
    suspended: bool | None = None
    limit: int = 50
    after: UUID | None = None
