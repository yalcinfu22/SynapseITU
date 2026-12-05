"""The current user of a request (ADR-0004, section 5).

Two layers:

- ``authenticate`` finds out who sends the request. The Auth system (WBS-1.1) replaces its
  body; until then nobody is logged in. Tests replace it with ``app.dependency_overrides``.
- ``get_current_user`` and ``get_optional_user`` add the rules that every route needs, so no
  route can forget them (NFR-03): a suspended account is refused (FR-05).

Routes depend only on ``get_current_user``, ``get_optional_user`` and ``CurrentUser``.
"""

from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends

from app.errors import ApiError

Role = Literal["student", "owner", "admin"]


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    role: Role
    verified: bool
    suspended: bool = False


async def authenticate() -> CurrentUser | None:
    """Who sends the request, or None. WBS-1.1 replaces this body; until then, nobody."""
    return None


Authenticated = Annotated[CurrentUser | None, Depends(authenticate)]


async def get_current_user(user: Authenticated) -> CurrentUser:
    """Login required: 401 without a user, 403 for a suspended account."""
    if user is None:
        raise ApiError(401, "not_authenticated", "Log in to continue.")
    if user.suspended:
        raise ApiError(403, "account_suspended", "This account is suspended.")
    return user


async def get_optional_user(user: Authenticated) -> CurrentUser | None:
    """Login optional. A suspended account is treated as a visitor: it can still read
    public pages, but it cannot act as itself."""
    if user is None or user.suspended:
        return None
    return user
