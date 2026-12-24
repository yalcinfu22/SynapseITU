"""Deliver in-app notifications and manage a recipient's inbox and preferences."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import cast
from uuid import UUID

from app.auth.current_user import CurrentUser
from app.errors import ApiError, FieldError, validation_error
from app.notifications.events import NotificationEvent, delivery_for
from app.notifications.models import (
    CATEGORIES,
    Category,
    DeliveryOutcome,
    Notification,
    NotificationCursor,
    NotificationPreference,
    ObjectReference,
)
from app.notifications.repository import NotificationRepository, NotificationWriteError

MAX_PAGE_SIZE = 100
# Proposed default for a category with no explicit preference row.
DEFAULT_ENABLED = True
# An e-mail copy of each in-app notice is on until the recipient turns it off.
DEFAULT_EMAIL = True


class NotificationService:
    def __init__(
        self,
        repository: NotificationRepository,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repository = repository
        self._clock = clock

    async def deliver(self, event: NotificationEvent) -> DeliveryOutcome:
        delivery = delivery_for(event, self._clock())
        try:
            return await self._repository.deliver_once(delivery, default_enabled=DEFAULT_ENABLED)
        except NotificationWriteError:
            pass
        raise NotificationWriteError("Notification delivery is temporarily unavailable.")

    async def list_inbox(
        self, actor: CurrentUser | None, *, limit: int = 50, after: NotificationCursor | None = None
    ) -> tuple[Notification, ...]:
        recipient = _recipient(actor)
        if type(limit) is not int or not 1 <= limit <= MAX_PAGE_SIZE:
            raise _invalid("limit", f"Enter a page size from 1 to {MAX_PAGE_SIZE}.")
        if after is not None and after.created_at.utcoffset() is None:
            raise _invalid("after", "Enter a time zone-aware inbox cursor.")
        return await self._repository.list_inbox(recipient, limit, after)

    async def unread_count(self, actor: CurrentUser | None) -> int:
        return await self._repository.count_unread(_recipient(actor))

    async def mark_read(self, actor: CurrentUser | None, notification_id: UUID) -> Notification:
        recipient = _recipient(actor)
        try:
            item = await self._repository.mark_read(recipient, notification_id, self._clock())
        except NotificationWriteError:
            pass
        else:
            if item is None:
                raise ApiError(404, "notification_not_found", "Notification not found.")
            return item
        raise _unavailable()

    async def open_notification(
        self, actor: CurrentUser | None, notification_id: UUID
    ) -> ObjectReference:
        # The destination module must still authorize access to the object.
        return (await self.mark_read(actor, notification_id)).target

    async def get_preferences(
        self, actor: CurrentUser | None
    ) -> tuple[NotificationPreference, ...]:
        recipient = _recipient(actor)
        stored = await self._repository.read_preferences(recipient)
        email = await self._repository.read_email_preferences(recipient)
        return tuple(
            NotificationPreference(
                category,
                stored.get(category, DEFAULT_ENABLED),
                email.get(category, DEFAULT_EMAIL),
            )
            for category in CATEGORIES
            if category != "university_import_failures" or (actor and actor.role == "admin")
        )

    async def set_preference(self, actor: CurrentUser | None, category: str, enabled: bool) -> None:
        recipient = _recipient(actor)
        if category not in CATEGORIES:
            raise _invalid("category", "Choose a known notification category.")
        if category == "university_import_failures" and (actor is None or actor.role != "admin"):
            raise ApiError(403, "forbidden", "Administrator access is required.")
        if not isinstance(enabled, bool):
            raise _invalid("enabled", "Choose true or false.")
        try:
            saved = await self._repository.save_preference(
                recipient, cast(Category, category), enabled
            )
        except NotificationWriteError:
            pass
        else:
            if not saved:
                raise ApiError(
                    404,
                    "notification_recipient_unavailable",
                    "Notification preferences are unavailable.",
                )
            return
        raise _unavailable()

    async def set_email_preference(
        self, actor: CurrentUser | None, category: str, enabled: bool
    ) -> None:
        recipient = _recipient(actor)
        if category not in CATEGORIES:
            raise _invalid("category", "Choose a known notification category.")
        if category == "university_import_failures" and (actor is None or actor.role != "admin"):
            raise ApiError(403, "forbidden", "Administrator access is required.")
        if not isinstance(enabled, bool):
            raise _invalid("enabled", "Choose true or false.")
        try:
            saved = await self._repository.save_email_preference(
                recipient, cast(Category, category), enabled, default_enabled=DEFAULT_ENABLED
            )
        except NotificationWriteError:
            pass
        else:
            if not saved:
                raise ApiError(
                    404,
                    "notification_recipient_unavailable",
                    "Notification preferences are unavailable.",
                )
            return
        raise _unavailable()


def _recipient(actor: CurrentUser | None) -> UUID:
    if actor is None:
        raise ApiError(401, "not_authenticated", "Log in to continue.")
    if actor.suspended:
        raise ApiError(403, "account_suspended", "This account is suspended.")
    return actor.id


def _invalid(field: str, message: str) -> ApiError:
    return validation_error(
        [FieldError(field=field, code="invalid_notification_input", message=message)]
    )


def _unavailable() -> ApiError:
    return ApiError(503, "notifications_unavailable", "Notifications are temporarily unavailable.")
