"""Confirmed, audited administrative changes to account access."""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import cast
from uuid import UUID

from app.admin.authorization import forbid_admin_self_change, require_admin
from app.admin.models import AdminAuditEvent
from app.admin.user_models import MAX_USER_PAGE_SIZE, MAX_USER_SEARCH_LENGTH, ManagedUser, UserQuery
from app.admin.user_repository import UserChangeConflict, UserManagementRepository, UserWriteError
from app.auth.current_user import CurrentUser, Role
from app.errors import ApiError, FieldError, validation_error

_ROLES = ("student", "owner", "admin")
_WRITE_CONFLICTS = {
    "actor_inactive": (403, "forbidden", "Administrator access is required."),
    "target_changed": (
        409,
        "user_state_changed",
        "The user's access changed. Reload and try again.",
    ),
    "last_active_admin": (
        409,
        "last_active_admin",
        "At least one active administrator is required.",
    ),
}


class UserManagementService:
    def __init__(
        self,
        repository: UserManagementRepository,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repository = repository
        self._clock = clock

    async def list_users(
        self, actor: CurrentUser, query: UserQuery | None = None
    ) -> tuple[ManagedUser, ...]:
        require_admin(actor)
        return await self._repository.list_users(
            _validate_query(query if query is not None else UserQuery())
        )

    async def change_role(
        self, actor: CurrentUser, user_id: UUID, role: str, *, confirmed: bool = False
    ) -> ManagedUser:
        require_admin(actor)
        _require_confirmation(confirmed)
        if role not in _ROLES:
            raise _invalid("role", "Choose a known role.")
        if role == "admin":
            raise ApiError(
                409,
                "admin_provisioning_required",
                "Administrator grants are unavailable through user management.",
            )
        forbid_admin_self_change(actor.id, user_id)
        previous = await self._get_user(user_id)
        if previous.role == role:
            raise ApiError(409, "role_unchanged", "The user already has this role.")
        return await self._apply(
            actor, previous, replace(previous, role=cast(Role, role)), "user.role_changed"
        )

    async def suspend(
        self, actor: CurrentUser, user_id: UUID, *, confirmed: bool = False
    ) -> ManagedUser:
        return await self._set_suspension(actor, user_id, True, confirmed)

    async def reactivate(
        self, actor: CurrentUser, user_id: UUID, *, confirmed: bool = False
    ) -> ManagedUser:
        return await self._set_suspension(actor, user_id, False, confirmed)

    async def _set_suspension(
        self, actor: CurrentUser, user_id: UUID, suspended: bool, confirmed: bool
    ) -> ManagedUser:
        require_admin(actor)
        _require_confirmation(confirmed)
        if suspended:
            forbid_admin_self_change(actor.id, user_id)
        previous = await self._get_user(user_id)
        if previous.suspended == suspended:
            raise ApiError(
                409, "suspension_unchanged", "The user already has this suspension state."
            )
        action = "user.suspended" if suspended else "user.reactivated"
        return await self._apply(actor, previous, replace(previous, suspended=suspended), action)

    async def _get_user(self, user_id: UUID) -> ManagedUser:
        user = await self._repository.get_user(user_id)
        if user is None:
            raise ApiError(404, "user_not_found", "User not found.")
        return user

    async def _apply(
        self, actor: CurrentUser, previous: ManagedUser, updated: ManagedUser, action: str
    ) -> ManagedUser:
        event = AdminAuditEvent(
            admin_id=actor.id,
            action=action,
            target_type="user",
            target_ref=str(previous.id),
            occurred_at=self._clock(),
        )
        try:
            return await self._repository.update_with_audit(previous, updated, event)
        except UserChangeConflict as conflict:
            error = ApiError(*_WRITE_CONFLICTS[conflict.reason])
        except UserWriteError:
            error = ApiError(
                503, "user_update_unavailable", "Could not update the user. Try again later."
            )
        raise error


def _require_confirmation(confirmed: bool) -> None:
    if confirmed is not True:
        raise _invalid("confirmed", "Confirm the account change.")


def _validate_query(query: UserQuery) -> UserQuery:
    if type(query.limit) is not int or not 1 <= query.limit <= MAX_USER_PAGE_SIZE:
        raise _invalid("limit", f"Enter a page size from 1 to {MAX_USER_PAGE_SIZE}.")
    if query.after is not None and not isinstance(query.after, UUID):
        raise _invalid("after", "Enter a valid user cursor.")
    if query.role is not None and query.role not in _ROLES:
        raise _invalid("role", "Choose a known role.")
    for field, value in (("verified", query.verified), ("suspended", query.suspended)):
        if value is not None and not isinstance(value, bool):
            raise _invalid(field, "Choose true or false.")
    if query.search is None:
        return query
    if not isinstance(query.search, str):
        raise _invalid("search", "Enter a search string.")
    # Let the repository use the same case mapping for the needle and the stored text.
    search = query.search.strip()
    if len(search) > MAX_USER_SEARCH_LENGTH or not search.isprintable():
        raise _invalid("search", f"Enter up to {MAX_USER_SEARCH_LENGTH} printable characters.")
    return replace(query, search=search or None)


def _invalid(field: str, message: str) -> ApiError:
    return validation_error([FieldError(field=field, code="invalid_user_input", message=message)])
