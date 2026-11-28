"""The current user of a request (ADR-0004, section 5).

The Auth system (WBS-1.1) replaces the bodies of ``get_current_user`` and
``get_optional_user``. Routes depend only on these two functions and on ``CurrentUser``,
so they do not change when it does. Tests replace both with ``app.dependency_overrides``.
"""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from app.errors import ApiError

Role = Literal["student", "owner", "admin"]


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    role: Role
    verified: bool
    suspended: bool = False


async def get_current_user() -> CurrentUser:
    """Login required. Until WBS-1.1 exists, nobody is logged in."""
    raise ApiError(401, "not_authenticated", "Log in to continue.")


async def get_optional_user() -> CurrentUser | None:
    """Login optional. Until WBS-1.1 exists, every request is anonymous."""
    return None
