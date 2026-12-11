"""User management persistence per ADR-0003."""

from typing import Literal, Protocol
from uuid import UUID

from app.admin.models import AdminAuditEvent
from app.admin.user_models import ManagedUser, UserQuery

type UserConflictReason = Literal["actor_inactive", "target_changed", "last_active_admin"]


class UserChangeConflict(Exception):
    def __init__(self, reason: UserConflictReason) -> None:
        super().__init__(reason)
        self.reason = reason


class UserWriteError(Exception):
    """The account and audit write failed and was rolled back."""


class UserManagementRepository(Protocol):
    async def list_users(self, query: UserQuery) -> tuple[ManagedUser, ...]:
        """Project only view fields. Combine all filters and match name or email literally.

        Match the search case-insensitively with bound parameters and escaped wildcards.
        Order by UUID ascending, exclude IDs at or below the after cursor and apply limit.
        """
        ...

    async def get_user(self, user_id: UUID) -> ManagedUser | None:
        """Read only the fields needed by the admin view."""
        ...

    async def update_with_audit(
        self, previous: ManagedUser, updated: ManagedUser, event: AdminAuditEvent
    ) -> ManagedUser:
        """Conditionally update access state and insert one audit row in one transaction.

        Protect actor and target access state until commit with row locks or equivalent
        isolation. Recheck the actor is an active Admin. Compare the target's
        current role and suspension state with previous. Reject a deleted or changed
        target. Serialize changes to active Admin membership and preserve at least one
        active Admin. Report these failures as UserChangeConflict without writing.

        Write only the changed role or suspension state. Set suspended_at from the
        event time or clear it on reactivation. Return the fresh projection after
        commit. A confirmed rollback of either write raises UserWriteError.
        """
        ...
