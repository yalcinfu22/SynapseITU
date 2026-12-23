"""Notification persistence contracts (ADR-0003, WBS-14.7)."""

from collections.abc import Mapping
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.notifications.models import (
    Category,
    DeliveryOutcome,
    Notification,
    NotificationCursor,
    NotificationDelivery,
)


class NotificationWriteError(Exception):
    """A notification write failed and was rolled back."""


class NotificationRepository(Protocol):
    async def deliver_once(
        self, delivery: NotificationDelivery, *, default_enabled: bool
    ) -> DeliveryOutcome:
        """Check current recipient eligibility and preference and insert in one transaction.

        Serialize these checks with account deletion and preference writes. Require an
        existing, unsuspended recipient. Use the unique (recipient_id, event_key) constraint
        to make concurrent deliveries safe. Never change a duplicate's read state.
        Return the outcome after commit. Raise NotificationWriteError on a known rollback.
        """
        ...

    async def list_inbox(
        self, recipient: UUID, limit: int, after: NotificationCursor | None
    ) -> tuple[Notification, ...]:
        """Return only this recipient's rows in (created_at, id) descending order.

        With a cursor, select rows strictly below it and always apply limit.
        """
        ...

    async def count_unread(self, recipient: UUID) -> int:
        """Count this recipient's rows whose read_at is null."""
        ...

    async def mark_read(
        self, recipient: UUID, notification_id: UUID, at: datetime
    ) -> Notification | None:
        """Set read_at once and return the row, scoped by both recipient and ID.

        Preserve an existing timestamp. Return None if there is no matching row.
        """
        ...

    async def read_preferences(self, recipient: UUID) -> Mapping[Category, bool]:
        """Read the recipient's explicit preferences."""
        ...

    async def save_preference(self, recipient: UUID, category: Category, enabled: bool) -> bool:
        """Upsert an explicit preference and return False if the recipient is unavailable."""
        ...

    async def read_email_preferences(self, recipient: UUID) -> Mapping[Category, bool]:
        """Read the recipient's explicit e-mail switches."""
        ...

    async def save_email_preference(
        self, recipient: UUID, category: Category, enabled: bool, *, default_enabled: bool
    ) -> bool:
        """Upsert the e-mail switch only. A new row takes ``default_enabled`` for in-app."""
        ...
