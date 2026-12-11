"""Authorization shared by administration services."""

from uuid import UUID

from app.auth.current_user import CurrentUser
from app.errors import ApiError


def require_admin(actor: CurrentUser) -> None:
    if actor.suspended:
        raise ApiError(403, "account_suspended", "This account is suspended.")
    if actor.role != "admin":
        raise ApiError(403, "forbidden", "Administrator access is required.")


def forbid_admin_self_change(actor_id: UUID, user_id: UUID) -> None:
    if user_id == actor_id:
        raise ApiError(409, "admin_self_change", "You cannot demote or suspend your own account.")
