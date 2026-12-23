"""PostgreSQL inbox. Delivery and preference writers lock the recipient first."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

from sqlalchemy import RowMapping, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.errors import ApiError
from app.notifications.models import (
    Category,
    DeliveryOutcome,
    Notification,
    NotificationCursor,
    NotificationDelivery,
    ObjectReference,
)
from app.notifications.repository import NotificationWriteError


def _item(row: RowMapping) -> Notification:
    return Notification(
        row["id"],
        row["kind"],
        ObjectReference(row["object_kind"], row["object_id"]),
        row["created_at"],
        row["read_at"],
    )


async def _recipient(db: AsyncSession, uid: UUID) -> bool | None:
    return await db.scalar(
        text("SELECT suspended_at IS NULL FROM users WHERE id=:uid FOR NO KEY UPDATE"), {"uid": uid}
    )


async def email_wanted(db: AsyncSession, uid: UUID, category: Category) -> bool:
    """An e-mail copy is on unless the recipient turned it off for the category."""
    stored = await db.scalar(
        text(
            "SELECT email_enabled FROM notification_preferences "
            "WHERE user_id=:uid AND event_type=:category"
        ),
        {"uid": uid, "category": category},
    )
    return True if stored is None else bool(stored)


async def record_delivery(
    db: AsyncSession, delivery: NotificationDelivery, default_enabled: bool
) -> DeliveryOutcome:
    """Worker owns the delivery transaction, including any outbox acknowledgement.

    Producers persist durable intents in their source transactions; do not call
    this function while holding source-module locks.
    """
    p = {"uid": delivery.recipient_id, "key": delivery.event_key, "category": delivery.category}
    active = await _recipient(db, delivery.recipient_id)
    if active is None:
        return DeliveryOutcome.RECIPIENT_UNAVAILABLE
    if delivery.category == "university_import_failures":
        # The recipient row is locked above; a demoted admin must not receive the notice.
        active = active and bool(
            await db.scalar(text("SELECT role = 'admin' FROM users WHERE id=:uid"), p)
        )
    enabled = await db.scalar(
        text(
            "SELECT enabled FROM notification_preferences WHERE user_id=:uid AND event_type=:category"
        ),
        p,
    )
    outcome = DeliveryOutcome.CREATED
    if not active:
        outcome = DeliveryOutcome.RECIPIENT_UNAVAILABLE
    elif not (default_enabled if enabled is None else enabled):
        outcome = DeliveryOutcome.DISABLED
    inserted = await db.scalar(
        text("""
        INSERT INTO notification_receipts (recipient_id,event_key,outcome) VALUES (:uid,:key,:outcome)
        ON CONFLICT DO NOTHING RETURNING outcome
    """),
        p | {"outcome": outcome.value},
    )
    if inserted is None:
        previous = await db.scalar(
            text(
                "SELECT outcome FROM notification_receipts WHERE recipient_id=:uid AND event_key=:key"
            ),
            p,
        )
        return DeliveryOutcome.DUPLICATE if previous == "created" else DeliveryOutcome(previous)
    if outcome == DeliveryOutcome.CREATED:
        n = delivery.notification
        await db.execute(
            text("""
            INSERT INTO notifications (id,recipient_id,event_key,kind,object_kind,object_id,created_at)
            VALUES (:id,:uid,:key,:kind,:target,:object,:at)
        """),
            p
            | {
                "id": n.id,
                "kind": n.kind,
                "target": n.target.kind,
                "object": n.target.id,
                "at": n.created_at,
            },
        )
    return outcome


class PostgresNotifications:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]):
        self.sessions = sessions

    @asynccontextmanager
    async def _transaction(self, *, write: bool = False) -> AsyncIterator[AsyncSession]:
        try:
            async with self.sessions.begin() as db:
                yield db
            return
        except (SQLAlchemyError, OSError):
            pass
        if write:
            raise NotificationWriteError("Notification update failed.") from None
        raise ApiError(
            503, "notifications_unavailable", "Notifications are temporarily unavailable."
        ) from None

    async def deliver_once(
        self, delivery: NotificationDelivery, *, default_enabled: bool
    ) -> DeliveryOutcome:
        async with self._transaction(write=True) as db:
            return await record_delivery(db, delivery, default_enabled)

    async def list_inbox(
        self, recipient: UUID, limit: int, after: NotificationCursor | None
    ) -> tuple[Notification, ...]:
        params = {"uid": recipient, "limit": limit}
        cursor = ""
        if after is not None:
            cursor = " AND (n.created_at,n.id) < (:at,:id)"
            params.update(at=after.created_at, id=after.id)
        async with self._transaction() as db:
            rows = await db.execute(
                text(
                    """
                SELECT n.* FROM notifications n JOIN users u ON u.id=n.recipient_id
                WHERE n.recipient_id=:uid AND u.suspended_at IS NULL
                  AND (n.kind <> 'university_import_failed' OR u.role = 'admin')
            """
                    + cursor
                    + " ORDER BY n.created_at DESC,n.id DESC LIMIT :limit"
                ),
                params,
            )
            return tuple(_item(row) for row in rows.mappings())

    async def count_unread(self, recipient: UUID) -> int:
        async with self._transaction() as db:
            return await db.scalar(
                text("""
                SELECT count(*) FROM notifications n JOIN users u ON u.id=n.recipient_id
                WHERE n.recipient_id=:uid AND n.read_at IS NULL AND u.suspended_at IS NULL
                  AND (n.kind <> 'university_import_failed' OR u.role = 'admin')
            """),
                {"uid": recipient},
            )

    async def mark_read(
        self, recipient: UUID, notification_id: UUID, at: datetime
    ) -> Notification | None:
        async with self._transaction(write=True) as db:
            if not await _recipient(db, recipient):
                return None
            row = (
                (
                    await db.execute(
                        text("""
                UPDATE notifications SET read_at=coalesce(read_at,:at)
                WHERE recipient_id=:uid AND id=:id
                  AND (kind <> 'university_import_failed' OR EXISTS (
                    SELECT 1 FROM users WHERE id=:uid AND role='admin')) RETURNING *
            """),
                        {"uid": recipient, "id": notification_id, "at": at},
                    )
                )
                .mappings()
                .one_or_none()
            )
            return _item(row) if row else None

    async def read_preferences(self, recipient: UUID) -> dict[Category, bool]:
        async with self._transaction() as db:
            rows = await db.execute(
                text("""
                SELECT event_type,enabled FROM notification_preferences p JOIN users u ON u.id=p.user_id
                WHERE user_id=:uid AND u.suspended_at IS NULL
            """),
                {"uid": recipient},
            )
            return dict(rows.tuples().all())

    async def read_email_preferences(self, recipient: UUID) -> dict[Category, bool]:
        async with self._transaction() as db:
            rows = await db.execute(
                text("""
                SELECT event_type,email_enabled FROM notification_preferences p
                JOIN users u ON u.id=p.user_id
                WHERE user_id=:uid AND u.suspended_at IS NULL
            """),
                {"uid": recipient},
            )
            return dict(rows.tuples().all())

    async def save_email_preference(
        self, recipient: UUID, category: Category, enabled: bool, *, default_enabled: bool
    ) -> bool:
        async with self._transaction(write=True) as db:
            if not await _recipient(db, recipient):
                return False
            # A new row keeps the in-app default; only the e-mail switch changes.
            await db.execute(
                text("""
                INSERT INTO notification_preferences (user_id,event_type,enabled,email_enabled)
                VALUES (:uid,:category,:in_app,:enabled)
                ON CONFLICT (user_id,event_type) DO UPDATE SET email_enabled=excluded.email_enabled
            """),
                {
                    "uid": recipient,
                    "category": category,
                    "in_app": default_enabled,
                    "enabled": enabled,
                },
            )
            return True

    async def save_preference(self, recipient: UUID, category: Category, enabled: bool) -> bool:
        async with self._transaction(write=True) as db:
            if not await _recipient(db, recipient):
                return False
            await db.execute(
                text("""
                INSERT INTO notification_preferences (user_id,event_type,enabled) VALUES (:uid,:category,:enabled)
                ON CONFLICT (user_id,event_type) DO UPDATE SET enabled=excluded.enabled
            """),
                {"uid": recipient, "category": category, "enabled": enabled},
            )
            return True
