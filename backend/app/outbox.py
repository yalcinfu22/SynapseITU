"""Transactional delivery queue. Producers supply their own open SQLAlchemy transaction."""

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import wraps
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.db import AsyncSession
from app.notifications.events import (
    DeadlineEvent,
    InvalidNotificationEvent,
    delivery_for,
    parse_event,
)
from app.notifications.models import DeliveryOutcome
from app.notifications.service import DEFAULT_ENABLED
from app.notifications.storage import email_wanted, record_delivery

FILE_ERASURE_TOPIC = "account.file_erasure"
VERIFICATION_TOPIC = "auth.verification_requested"
# An e-mail copy of one created in-app notice. The payload names only the notice.
EMAIL_TOPIC = "notification.email"
DELIVERY_TOPICS = (
    "application.status_changed",
    "application.submitted",
    "board.answer_created",
    "interest.changed",
    "moderation.outcome",
    "deadline.approaching",
    "boost.settled",
    "university_import.failed",
    "data_export.finished",
)
type DeadlineCheck = Callable[[AsyncSession, DeadlineEvent], Awaitable[bool]]


async def require_delivery_schema(engine: AsyncEngine) -> None:
    """Fail during opt-in startup if the delivery schema has not been installed."""
    async with engine.connect() as db:
        ready = await db.scalar(
            text("""
                SELECT to_regclass('outbox_events') IS NOT NULL
                   AND to_regclass('notifications') IS NOT NULL
                   AND to_regclass('notification_receipts') IS NOT NULL
                   AND to_regclass('notification_preferences') IS NOT NULL
            """)
        )
    if not ready:
        raise RuntimeError("Notification delivery schema is unavailable.")


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class OutboxUnavailable(SQLAlchemyError):
    """A sanitized notification storage failure."""


def _storage_boundary[**P, R](operation: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """Raise outside the driver's exception context so traceback logging cannot reveal a row."""

    @wraps(operation)
    async def guarded(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return await operation(*args, **kwargs)
        except (SQLAlchemyError, OSError):
            pass
        raise OutboxUnavailable("Delivery storage is temporarily unavailable.")

    return guarded


@_storage_boundary
async def _insert(
    db: AsyncSession, topic: str, identity: str, payload: str, *, subject: UUID | None = None
) -> str:
    if not db.in_transaction():
        raise RuntimeError("Enqueue requires the producer transaction.")
    key = _digest(f"{topic}/{identity}")
    fingerprint = _digest(payload)
    available = True
    if subject is not None:
        available = bool(
            await db.scalar(
                text("SELECT true FROM users WHERE id=:id FOR KEY SHARE"), {"id": subject}
            )
        )
    inserted = await db.scalar(
        text("""
        INSERT INTO outbox_events (event_key,topic,fingerprint,payload,subject_id,outcome,finished_at)
        VALUES (:key,:topic,:fingerprint,CAST(:payload AS jsonb),:subject,:outcome,
                CASE WHEN CAST(:outcome AS text) IS NOT NULL THEN clock_timestamp() END)
        ON CONFLICT (event_key) DO NOTHING RETURNING event_key
    """),
        {
            "key": key,
            "topic": topic,
            "fingerprint": fingerprint,
            "payload": payload if available else None,
            "subject": subject if available else None,
            "outcome": None if available else "recipient_unavailable",
        },
    )
    if inserted is None:
        original = await db.scalar(
            text("SELECT fingerprint FROM outbox_events WHERE event_key=:key"), {"key": key}
        )
        if original != fingerprint:
            raise ValueError("Conflicting payload for an existing delivery identity.")
    return key


async def enqueue_notification(db: AsyncSession, topic: str, payload: str | bytes) -> None:
    if topic not in DELIVERY_TOPICS:
        raise ValueError("Unsupported notification topic.")
    event = parse_event(topic, payload)
    if isinstance(event, DeadlineEvent):
        event = event.model_copy(update={"deadline_at": event.deadline_at.astimezone(UTC)})
    delivery = delivery_for(event, datetime.now(UTC))
    await _insert(
        db,
        topic,
        f"{event.recipient_id}/{delivery.event_key}",
        event.model_dump_json(),
        subject=event.recipient_id,
    )


async def enqueue_verification(db: AsyncSession, user_id: UUID) -> None:
    """A nonce-keyed, recipient-scoped intent. No raw credential or email in the queue."""
    await _insert(
        db,
        VERIFICATION_TOPIC,
        str(uuid4()),
        json.dumps({"user_id": str(user_id)}, separators=(",", ":")),
        subject=user_id,
    )


async def enqueue_file_erasure(db: AsyncSession, object_id: UUID) -> None:
    """Queue an immutable non-CV file identity without retaining its owner."""
    key = await _insert(db, FILE_ERASURE_TOPIC, str(object_id), "{}")
    await db.execute(
        text("""
            INSERT INTO account_erasure_files(event_key,object_id)
            SELECT event_key,:object FROM outbox_events
            WHERE event_key=:key AND outcome IS NULL
            ON CONFLICT (event_key) DO NOTHING
        """),
        {"key": key, "object": object_id},
    )


async def close_exhausted_verifications(db: AsyncSession, user_id: UUID) -> None:
    """Close manual requests while the caller holds the user's row lock.

    Lock all existing delivery rows first, so a concurrently exhausted intent
    cannot retain a subject reference after normal or manual verification.
    Workers do not acquire a user lock while holding these outbox row locks.
    """
    params = {"id": user_id, "topic": VERIFICATION_TOPIC}
    await db.execute(
        text("""
            SELECT event_key FROM outbox_events WHERE subject_id=:id AND topic=:topic
            ORDER BY event_key FOR UPDATE
        """),
        params,
    )
    await db.execute(
        text("""
            UPDATE outbox_events SET subject_id=NULL
            WHERE subject_id=:id AND topic=:topic AND outcome='exhausted'
        """),
        params,
    )


@dataclass(frozen=True)
class Claim:
    event_key: str
    claim_id: UUID
    topic: str
    payload: str = field(repr=False)
    attempts: int = 0
    subject_id: UUID | None = field(default=None, repr=False)


class PostgresOutbox:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]):
        self.sessions = sessions

    @_storage_boundary
    async def claim(self, topics: Sequence[str]) -> Claim | None:
        """Commit one lease before handing off work. An expired final claim is terminal."""
        if any(topic not in DELIVERY_TOPICS for topic in topics):
            raise ValueError("Unsupported notification topic.")
        return await self._claim(topics)

    @_storage_boundary
    async def claim_verification(self) -> Claim | None:
        return await self._claim((VERIFICATION_TOPIC,))

    async def _claim(self, topics: Sequence[str]) -> Claim | None:
        while True:
            async with self.sessions.begin() as db:
                row = (
                    (
                        await db.execute(
                            text("""
                    SELECT event_key,topic,payload::text AS body,attempt_count,dispatch_started,subject_id FROM outbox_events
                    WHERE outcome IS NULL AND available_at <= clock_timestamp() AND topic=ANY(CAST(:topics AS text[]))
                    ORDER BY available_at,event_key LIMIT 1 FOR UPDATE SKIP LOCKED
                """),
                            {"topics": list(topics)},
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if row is None:
                    return None
                key = row["event_key"]
                if row["dispatch_started"] or row["attempt_count"] == 4:
                    await self._finish(
                        db, key, "delivery_uncertain" if row["dispatch_started"] else "exhausted"
                    )
                    continue
                token = uuid4()
                await db.execute(
                    text("""
                    UPDATE outbox_events SET attempt_count=attempt_count+1, claim_id=:token,
                        available_at=clock_timestamp()+interval '5 minutes' WHERE event_key=:key
                """),
                    {"token": token, "key": key},
                )
                mailed = row["topic"] in (VERIFICATION_TOPIC, EMAIL_TOPIC)
                return Claim(
                    key,
                    token,
                    row["topic"],
                    row["body"],
                    row["attempt_count"] if mailed else 0,
                    row["subject_id"] if mailed else None,
                )

    @_storage_boundary
    async def claim_email(self) -> Claim | None:
        return await self._claim((EMAIL_TOPIC,))

    @_storage_boundary
    async def begin_email_dispatch(self, claim: Claim) -> bool:
        """The same SMTP admission fence as a verification mail."""
        return await self._begin_dispatch(claim, EMAIL_TOPIC)

    @_storage_boundary
    async def finish_email(self, claim: Claim, outcome: str) -> None:
        if outcome not in {
            "handled",
            "recipient_unavailable",
            "delivery_uncertain",
            "invalid_payload",
        }:
            raise ValueError("Invalid e-mail outcome.")
        async with self.sessions.begin() as db:
            if await self._owns(db, claim, EMAIL_TOPIC):
                await self._finish(db, claim.event_key, outcome)

    @_storage_boundary
    async def retry_email(self, claim: Claim, retry_at: datetime | None) -> None:
        """Retry only a confirmed pre-submission failure, like a verification mail."""
        async with self.sessions.begin() as db:
            if not await self._owns(db, claim, EMAIL_TOPIC):
                return
            if retry_at is None:
                await self._finish(db, claim.event_key, "exhausted")
                return
            await db.execute(
                text("""
                    UPDATE outbox_events SET claim_id=NULL,dispatch_started=false,available_at=:retry
                    WHERE event_key=:key
                """),
                {"key": claim.event_key, "retry": retry_at},
            )

    @_storage_boundary
    async def begin_verification_dispatch(self, claim: Claim) -> bool:
        """Persist the SMTP admission fence before any external send."""
        return await self._begin_dispatch(claim, VERIFICATION_TOPIC)

    async def _begin_dispatch(self, claim: Claim, topic: str) -> bool:
        async with self.sessions.begin() as db:
            return bool(
                await db.scalar(
                    text("""
                    UPDATE outbox_events SET dispatch_started=true
                    WHERE event_key=:key AND claim_id=:token AND topic=:topic
                      AND outcome IS NULL AND available_at > clock_timestamp()
                      AND NOT dispatch_started
                    RETURNING true
                """),
                    {"key": claim.event_key, "token": claim.claim_id, "topic": topic},
                )
            )

    @_storage_boundary
    async def finish_verification(self, claim: Claim, outcome: str) -> None:
        if outcome not in {
            "handled",
            "recipient_unavailable",
            "delivery_uncertain",
            "invalid_payload",
        }:
            raise ValueError("Invalid verification outcome.")
        async with self.sessions.begin() as db:
            if await self._owns_verification(db, claim):
                await self._finish(db, claim.event_key, outcome)

    @staticmethod
    async def _owns_verification(db: AsyncSession, claim: Claim) -> bool:
        return await PostgresOutbox._owns(db, claim, VERIFICATION_TOPIC)

    @staticmethod
    async def _owns(db: AsyncSession, claim: Claim, topic: str) -> bool:
        return bool(
            await db.scalar(
                text("""
                SELECT true FROM outbox_events
                WHERE event_key=:key AND claim_id=:token AND topic=:topic
                  AND outcome IS NULL AND available_at > clock_timestamp()
                FOR UPDATE
            """),
                {"key": claim.event_key, "token": claim.claim_id, "topic": topic},
            )
        )

    @_storage_boundary
    async def retry_verification(self, claim: Claim, retry_at: datetime | None) -> None:
        """Retry only a confirmed pre-submission failure, retaining the attempt count."""
        async with self.sessions.begin() as db:
            if not await self._owns_verification(db, claim):
                return
            if retry_at is None:
                await self._finish(db, claim.event_key, "exhausted")
                return
            await db.execute(
                text("""
                    UPDATE outbox_events SET claim_id=NULL,dispatch_started=false,available_at=:retry
                    WHERE event_key=:key
                """),
                {"key": claim.event_key, "retry": retry_at},
            )

    @staticmethod
    async def _finish(db: AsyncSession, key: str, outcome: str) -> None:
        # Caller holds the row lock. Discard the payload once no worker needs it.
        # Only an exhausted verification retains its account reference for manual review.
        await db.execute(
            text("""
            UPDATE outbox_events SET outcome=:outcome,finished_at=clock_timestamp(),payload=NULL,
                claim_id=NULL,dispatch_started=false,
                subject_id=CASE WHEN topic=:verification_topic AND :outcome='exhausted'
                    AND attempt_count=4 AND EXISTS (
                        SELECT 1 FROM users WHERE id=outbox_events.subject_id
                          AND verified_at IS NULL AND suspended_at IS NULL
                          AND role IN ('student','owner')
                    ) THEN subject_id ELSE NULL END WHERE event_key=:key
        """),
            {"outcome": outcome, "key": key, "verification_topic": VERIFICATION_TOPIC},
        )

    @staticmethod
    async def _owned(db: AsyncSession, claim: Claim) -> bool:
        return bool(
            await db.scalar(
                text("""
                    SELECT true FROM outbox_events
                    WHERE event_key=:key AND claim_id=:token AND outcome IS NULL
                      AND available_at > clock_timestamp() AND NOT dispatch_started
                    FOR UPDATE
                """),
                {"key": claim.event_key, "token": claim.claim_id},
            )
        )

    @_storage_boundary
    async def process_file_erasure(
        self, remove_if_present: Callable[[UUID], Awaitable[None]]
    ) -> bool:
        """Run one idempotent removal. Preserve unresolved targets after exhaustion."""
        claim = await self._claim((FILE_ERASURE_TOPIC,))
        if claim is None:
            return False
        params = {"key": claim.event_key}
        async with self.sessions.begin() as db:
            if not await self._owned(db, claim):
                return True
            object_id = await db.scalar(
                text("SELECT object_id FROM account_erasure_files WHERE event_key=:key"), params
            )
        if object_id is None:
            raise OutboxUnavailable("File erasure target is unavailable.")
        try:
            await asyncio.wait_for(remove_if_present(object_id), timeout=30)
        except FileNotFoundError:
            pass
        except (OSError, TimeoutError):
            async with self.sessions.begin() as db:
                if await self._owned(db, claim):
                    await db.execute(
                        text("""
                            UPDATE outbox_events
                            SET claim_id=NULL,available_at=clock_timestamp()+interval '30 seconds'
                            WHERE event_key=:key
                        """),
                        params,
                    )
            return True
        async with self.sessions.begin() as db:
            if await self._owned(db, claim):
                await db.execute(
                    text("DELETE FROM account_erasure_files WHERE event_key=:key"), params
                )
                await self._finish(db, claim.event_key, "handled")
        return True

    @_storage_boundary
    async def process_notification(
        self,
        topics: Sequence[str],
        *,
        deadline_check: DeadlineCheck | None = None,
    ) -> bool:
        if deadline_check is None:
            topics = tuple(topic for topic in topics if topic != "deadline.approaching")
        if not topics:
            return False
        claim = await self.claim(topics)
        if claim is None:
            return False
        async with self.sessions.begin() as db:
            try:
                event = parse_event(claim.topic, claim.payload)
            except InvalidNotificationEvent:
                event = None
            if event is not None:
                # Deletion takes the user lock before the FK action touches the queue.
                await db.execute(
                    text("SELECT id FROM users WHERE id=:id FOR NO KEY UPDATE"),
                    {"id": event.recipient_id},
                )
            if not await self._owned(db, claim):
                return False
            if event is None:
                outcome = "invalid_payload"
            elif isinstance(event, DeadlineEvent) and (
                deadline_check is None or not await deadline_check(db, event)
            ):
                # The occurrence is obsolete. Complete it without a visible notice.
                outcome = "handled"
            else:
                delivery = delivery_for(event, datetime.now(UTC))
                recorded = await record_delivery(db, delivery, DEFAULT_ENABLED)
                outcome = recorded.value
                if recorded == DeliveryOutcome.CREATED and await email_wanted(
                    db, delivery.recipient_id, delivery.category
                ):
                    # Same transaction: the copy exists exactly when the notice does.
                    await _insert(
                        db,
                        EMAIL_TOPIC,
                        f"{delivery.recipient_id}/{delivery.event_key}",
                        json.dumps(
                            {"notification_id": str(delivery.notification.id)},
                            separators=(",", ":"),
                        ),
                        subject=delivery.recipient_id,
                    )
            await self._finish(db, claim.event_key, outcome)
        # A DB failure rolls back both writes. The committed lease enables bounded recovery.
        return True
