"""The current user of a request (ADR-0004, section 5).

Two layers:

- ``authenticate`` resolves a presented access credential against current session and user state.
  Tests can replace it with ``app.dependency_overrides``.
- ``get_current_user`` and ``get_optional_user`` add the rules that every route needs, so no
  route can forget them (NFR-03): a suspended account is refused (FR-05).

Routes depend only on ``get_current_user``, ``get_optional_user`` and ``CurrentUser``.
"""

from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, Request

from app.errors import ApiError

Role = Literal["student", "owner", "admin"]


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    role: Role
    verified: bool
    suspended: bool = False


def bearer_token(request: Request) -> str | None:
    values = request.headers.getlist("authorization")
    if not values:
        return None
    scheme, _, token = values[0].partition(" ")
    if len(values) != 1 or scheme.lower() != "bearer" or not token or " " in token:
        raise ApiError(401, "not_authenticated", "Log in to continue.")
    return token


async def authenticate(request: Request) -> CurrentUser | None:
    token = bearer_token(request)
    if token is None:
        return None
    factory = getattr(request.app.state, "auth_service_factory", None)
    if factory is None:
        raise ApiError(503, "not_configured", "Authentication is unavailable.")
    async with factory() as service:
        return await service.resolve(token)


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
