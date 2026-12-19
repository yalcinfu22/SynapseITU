"""A user directory for unit and acceptance tests (WBS-1.1 #173, used by #109).

``known(user)`` registers a test user so the interest-request service finds the recipient;
``KnownUsers()`` is the directory to give the service. Users that are never registered do
not exist, as in the database.
"""

from uuid import UUID

from app.auth.current_user import CurrentUser
from app.auth.user_directory import DirectoryUser

_KNOWN: dict[UUID, DirectoryUser] = {}


def known(
    user: CurrentUser,
    *,
    role: str | None = None,
    verified: bool | None = None,
    suspended: bool | None = None,
):
    """Register ``user`` (its role, verification and suspension; override with the keywords,
    for example after an admin's change) and return it: ``student = known(person())``."""
    _KNOWN[user.id] = DirectoryUser(
        id=user.id,
        role=user.role if role is None else role,
        verified=user.verified if verified is None else verified,
        suspended=user.suspended if suspended is None else suspended,
    )
    return user


class KnownUsers:
    """``UserDirectory`` over the registered test users."""

    async def get(self, user_id: UUID) -> DirectoryUser | None:
        return _KNOWN.get(user_id)
