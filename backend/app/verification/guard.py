"""Read-only mode for unverified users (WBS-1.2; US-05, FR-03).

A route that posts, applies or sends an interest request depends on ``require_verified``:

    @router.post("/applications")
    async def apply(user: Annotated[CurrentUser, Depends(require_verified)]) -> ...

Login and suspension are checked first by ``get_current_user``.
"""

from typing import Annotated

from fastapi import Depends

from app.auth.current_user import CurrentUser, get_current_user
from app.errors import ApiError

NOT_VERIFIED_MESSAGE = (
    "Verify your e-mail address first: open the link in the verification e-mail, "
    "or ask for a new one on your account page."
)


async def require_verified(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    if not user.verified:
        raise ApiError(403, "not_verified", NOT_VERIFIED_MESSAGE)
    return user
