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
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.auth.recovery import ResetDeliveryIntent
from app.auth.registration import VerificationDeliveryIntent
from app.auth.tokens import digest_opaque_token
from app.db import AsyncSession
from app.notifications.events import (
    NOTIFICATION_TOPICS,
    DeadlineEvent,
    InvalidNotificationEvent,
    delivery_for,
    parse_event,
)
from app.notifications.service import DEFAULT_ENABLED
from app.notifications.storage import record_delivery

type DeadlineCheck = Callable[[AsyncSession, DeadlineEvent], Awaitable[bool]]

VERIFY = "auth.verification_requested"
RESET = "auth.reset_requested"
FILE_ERASURE = "account.file_erasure"


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class OutboxUnavailable(SQLAlchemyError):
    """Safe storage failure, also understood by the auth transaction adapters."""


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


async def enqueue_verification(db: AsyncSession, intent: VerificationDeliveryIntent) -> None:
    if not isinstance(intent.user_id, UUID):
        raise ValueError("Invalid verification intent.")
    await _insert(
        db,
        VERIFY,
        str(intent.user_id),
        json.dumps({"user_id": str(intent.user_id)}),
        subject=intent.user_id,
    )


async def enqueue_reset(db: AsyncSession, intent: ResetDeliveryIntent) -> None:
    # This independently generated nonce is not the reset credential. Derivation also needs
    # PasswordRecovery's separately provisioned HMAC key.
    nonce_hash = digest_opaque_token(intent.nonce)
    await _insert(db, RESET, nonce_hash, json.dumps({"nonce": intent.nonce}))


@_storage_boundary
async def enqueue_file_erasure(db: AsyncSession, object_id: UUID) -> None:
    """Persist an opaque, never-reused storage object ID before metadata erasure."""
    if not isinstance(object_id, UUID):
        raise ValueError("Invalid storage object reference.")
    key = await _insert(db, FILE_ERASURE, str(object_id), "{}")
    await db.execute(
        text("""
        INSERT INTO account_erasure_files (event_key,object_id)
        SELECT event_key, :object_id FROM outbox_events WHERE event_key=:key AND outcome IS NULL
        ON CONFLICT (event_key) DO NOTHING
        """),
        {"key": key, "object_id": object_id},
    )


@dataclass(frozen=True)
class Claim:
    event_key: str
    claim_id: UUID
    topic: str
    payload: str = field(repr=False)


class RetryBeforeSend(Exception):
    """Mail handler guarantees SMTP could not have accepted this attempt."""


class PostgresOutbox:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]):
        self.sessions = sessions

    @_storage_boundary
    async def claim(self, topics: Sequence[str]) -> Claim | None:
        """Commit one lease before handing off work. An expired final claim is terminal."""
        while True:
            async with self.sessions.begin() as db:
                row = (
                    (
                        await db.execute(
                            text("""
                    SELECT event_key,topic,payload::text AS body,attempt_count,dispatch_started FROM outbox_events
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
                return Claim(key, token, row["topic"], row["body"])

    @staticmethod
    async def _finish(db: AsyncSession, key: str, outcome: str) -> None:
        # Caller holds the row lock. Discard the payload once no worker needs it.
        await db.execute(
            text("""
            UPDATE outbox_events SET outcome=:outcome,finished_at=clock_timestamp(),payload=NULL,
                claim_id=NULL,dispatch_started=false,subject_id=NULL WHERE event_key=:key
        """),
            {"outcome": outcome, "key": key},
        )

    @staticmethod
    async def _owned(db: AsyncSession, claim: Claim, *, before_dispatch: bool = False) -> bool:
        condition = (
            " AND available_at > clock_timestamp() AND NOT dispatch_started"
            if before_dispatch
            else ""
        )
        return bool(
            await db.scalar(
                text(
                    """
            SELECT true FROM outbox_events WHERE event_key=:key AND claim_id=:token
        """
                    + condition
                    + " FOR UPDATE"
                ),
                {"key": claim.event_key, "token": claim.claim_id},
            )
        )

    async def _retry(self, claim: Claim) -> None:
        async with self.sessions.begin() as db:
            if await self._owned(db, claim):
                await db.execute(
                    text("""
                    UPDATE outbox_events SET claim_id=NULL,dispatch_started=false,
                        available_at=clock_timestamp()+interval '10 seconds'*attempt_count,
                        outcome=CASE WHEN attempt_count=4 THEN 'exhausted' END,
                        finished_at=CASE WHEN attempt_count=4 THEN clock_timestamp() END,
                        subject_id=CASE WHEN attempt_count<4 THEN subject_id END,
                        payload=CASE WHEN attempt_count<4 THEN payload END
                    WHERE event_key=:key
                """),
                    {"key": claim.event_key},
                )

    @_storage_boundary
    async def process_notification(
        self,
        topics: Sequence[str] = NOTIFICATION_TOPICS,
        *,
        deadline_check: DeadlineCheck | None = None,
    ) -> bool:
        if any(topic not in NOTIFICATION_TOPICS for topic in topics):
            raise ValueError("Invalid notification topic.")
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
                    text("SELECT id FROM users WHERE id=:id FOR UPDATE"), {"id": event.recipient_id}
                )
            if not await self._owned(db, claim, before_dispatch=True):
                return False
            if event is None:
                outcome = "invalid_payload"
            elif isinstance(event, DeadlineEvent) and (
                deadline_check is None or not await deadline_check(db, event)
            ):
                # The occurrence is obsolete. Clear its payload through the same
                # fenced terminal write without creating an inbox item.
                outcome = "handled"
            else:
                delivery = delivery_for(event, datetime.now(UTC))
                outcome = (await record_delivery(db, delivery, DEFAULT_ENABLED)).value
            await self._finish(db, claim.event_key, outcome)
        # A DB failure rolls back both writes. The committed lease enables bounded recovery.
        return True

    @_storage_boundary
    async def process_file_erasure(
        self, remove_if_present: Callable[[UUID], Awaitable[None]]
    ) -> bool:
        """The reviewed storage adapter treats an already absent object as success."""
        claim = await self.claim((FILE_ERASURE,))
        if claim is None:
            return False
        async with self.sessions.begin() as db:
            if not await self._owned(db, claim, before_dispatch=True):
                return False
            object_id = await db.scalar(
                text("SELECT object_id FROM account_erasure_files WHERE event_key=:key"),
                {"key": claim.event_key},
            )
            if object_id is None:
                await self._finish(db, claim.event_key, "invalid_payload")
                return True

        # No database transaction spans storage I/O. Repeated removal of the same
        # immutable object is safe after a timeout, cancellation or lease expiry.
        try:
            async with asyncio.timeout(30):
                await remove_if_present(object_id)
        except Exception:
            # Storage exceptions can contain private paths or provider diagnostics.
            await self._retry(claim)
        else:
            async with self.sessions.begin() as db:
                if await self._owned(db, claim):
                    await db.execute(
                        text("DELETE FROM account_erasure_files WHERE event_key=:key"),
                        {"key": claim.event_key},
                    )
                    await self._finish(db, claim.event_key, "handled")
        return True

    async def process_verification(
        self, handler: Callable[[str, VerificationDeliveryIntent], Awaitable[None]]
    ) -> bool:
        return await self._process_mail(VERIFY, handler)

    async def process_reset(
        self, handler: Callable[[str, ResetDeliveryIntent], Awaitable[None]]
    ) -> bool:
        return await self._process_mail(RESET, handler)

    @_storage_boundary
    async def _process_mail(self, topic, handler) -> bool:
        claim = await self.claim((topic,))
        if claim is None:
            return False
        async with self.sessions.begin() as db:
            if not await self._owned(db, claim, before_dispatch=True):
                return False
            body = json.loads(claim.payload)
            try:
                if (
                    topic == VERIFY
                    and isinstance(body, dict)
                    and set(body) == {"user_id"}
                    and isinstance(body["user_id"], str)
                ):
                    intent = VerificationDeliveryIntent(UUID(body["user_id"]))
                elif (
                    topic == RESET
                    and isinstance(body, dict)
                    and set(body) == {"nonce"}
                    and isinstance(body["nonce"], str)
                ):
                    digest_opaque_token(body["nonce"])
                    intent = ResetDeliveryIntent(body["nonce"])
                else:
                    raise ValueError
            except ValueError:
                await self._finish(db, claim.event_key, "invalid_payload")
                return True
            await db.execute(
                text("UPDATE outbox_events SET dispatch_started=true WHERE event_key=:key"),
                {"key": claim.event_key},
            )
        # No queue transaction spans the handler. Cancellation/crash leaves a durable dispatch
        # marker. A subsequent worker quarantines it instead of blindly sending twice.
        try:
            await handler(claim.event_key, intent)
        except RetryBeforeSend:
            await self._retry(claim)
            return True
        except Exception:
            outcome = "delivery_uncertain"
        else:
            outcome = "handled"
        async with self.sessions.begin() as db:
            if await self._owned(db, claim):
                await self._finish(db, claim.event_key, outcome)
        return True
