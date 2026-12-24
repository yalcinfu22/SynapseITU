import asyncio
import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID

import pytest

from app.auth.current_user import CurrentUser
from app.errors import ApiError
from app.notifications.events import (
    AnswerEvent,
    ApplicationStatusEvent,
    BoostEvent,
    DataExportEvent,
    DeadlineEvent,
    InterestEvent,
    InvalidNotificationEvent,
    ModerationEvent,
    delivery_for,
    paid_boost_from_credit_row,
    parse_event,
)
from app.notifications.models import (
    Category,
    DeliveryOutcome,
    Notification,
    NotificationCursor,
    NotificationDelivery,
    ObjectReference,
)
from app.notifications.repository import NotificationWriteError
from app.notifications.service import NotificationService

NOW = datetime(2026, 12, 6, 12, tzinfo=UTC)
STUDENT = CurrentUser(UUID(int=501), "student", verified=True)
OWNER = CurrentUser(UUID(int=502), "owner", verified=True)
FIRST = UUID(int=50)
SECOND = UUID(int=51)
EVENT = AnswerEvent(recipient_id=STUDENT.id, reply_id=FIRST)
PRIVATE = "do not expose test@example.test"


class NotificationStore:
    """Single commit point and lock for contract tests, without PostgreSQL."""

    def __init__(self) -> None:
        self.users = {STUDENT.id, OWNER.id}
        self.rows: dict[tuple[UUID, str], Notification] = {}
        self.suppressed: set[tuple[UUID, str]] = set()
        self.preferences: dict[tuple[UUID, Category], bool] = {}
        self.emails: dict[tuple[UUID, Category], bool] = {}
        self.lock = asyncio.Lock()
        self.fail_writes = False
        self.calls = 0
        self.keys: list[str] = []

    async def deliver_once(
        self, delivery: NotificationDelivery, *, default_enabled: bool
    ) -> DeliveryOutcome:
        self.calls += 1
        self.keys.append(delivery.event_key)
        async with self.lock:
            await asyncio.sleep(0)
            recipient = delivery.recipient_id
            item = delivery.notification
            key = recipient, delivery.event_key
            if recipient not in self.users:
                return DeliveryOutcome.RECIPIENT_UNAVAILABLE
            if key in self.rows:
                return DeliveryOutcome.DUPLICATE
            if key in self.suppressed:
                return DeliveryOutcome.DISABLED
            if not self.preferences.get((recipient, delivery.category), default_enabled):
                self.check_write()
                self.suppressed.add(key)
                return DeliveryOutcome.DISABLED
            staged = self.rows | {key: item}
            self.check_write()
            self.rows = staged
            return DeliveryOutcome.CREATED

    async def list_inbox(
        self, recipient: UUID, limit: int, after: NotificationCursor | None
    ) -> tuple[Notification, ...]:
        self.calls += 1
        return tuple(
            sorted(
                (
                    item
                    for (user, _), item in self.rows.items()
                    if user == recipient
                    and (after is None or (item.created_at, item.id) < (after.created_at, after.id))
                ),
                key=lambda item: (item.created_at, item.id),
                reverse=True,
            )
        )[:limit]

    async def count_unread(self, recipient: UUID) -> int:
        self.calls += 1
        return sum(
            item.read_at is None for (user, _), item in self.rows.items() if user == recipient
        )

    async def mark_read(
        self, recipient: UUID, notification_id: UUID, at: datetime
    ) -> Notification | None:
        self.calls += 1
        for key, item in self.rows.items():
            if key[0] == recipient and item.id == notification_id:
                if item.read_at is None:
                    item = replace(item, read_at=at)
                    self.check_write()
                    self.rows[key] = item
                return item
        return None

    async def read_preferences(self, recipient: UUID) -> dict[Category, bool]:
        self.calls += 1
        return {
            category: enabled
            for (user, category), enabled in self.preferences.items()
            if user == recipient
        }

    async def save_preference(self, recipient: UUID, category: Category, enabled: bool) -> bool:
        self.calls += 1
        if recipient not in self.users:
            return False
        self.check_write()
        self.preferences[recipient, category] = enabled
        return True

    async def read_email_preferences(self, recipient: UUID) -> dict[Category, bool]:
        self.calls += 1
        return {
            category: enabled
            for (user, category), enabled in self.emails.items()
            if user == recipient
        }

    async def save_email_preference(
        self, recipient: UUID, category: Category, enabled: bool, *, default_enabled: bool
    ) -> bool:
        self.calls += 1
        if recipient not in self.users:
            return False
        self.check_write()
        self.preferences.setdefault((recipient, category), default_enabled)
        self.emails[recipient, category] = enabled
        return True

    def check_write(self) -> None:
        if self.fail_writes:
            raise NotificationWriteError(PRIVATE)


@pytest.fixture
def store() -> NotificationStore:
    return NotificationStore()


@pytest.fixture
def service(store: NotificationStore) -> NotificationService:
    return NotificationService(store, clock=lambda: NOW)


@pytest.mark.parametrize(
    ("event", "kind", "target"),
    [
        (
            ApplicationStatusEvent(
                recipient_id=STUDENT.id, application_id=FIRST, transition_id=SECOND
            ),
            "application_status",
            ObjectReference("application", FIRST),
        ),
        (EVENT, "answer", ObjectReference("post", FIRST)),
        (
            InterestEvent(recipient_id=STUDENT.id, request_id=FIRST, phase="sent"),
            "interest_sent",
            ObjectReference("interest_request", FIRST),
        ),
        (
            DeadlineEvent(recipient_id=STUDENT.id, opportunity_id=FIRST, deadline_at=NOW),
            "deadline",
            ObjectReference("opportunity", FIRST),
        ),
        (
            ModerationEvent(recipient_id=STUDENT.id, report_id=FIRST, outcome="post_hidden"),
            "post_hidden",
            ObjectReference("moderation_outcome", FIRST),
        ),
        (
            ModerationEvent(recipient_id=STUDENT.id, report_id=FIRST, outcome="user_warned"),
            "user_warned",
            ObjectReference("moderation_outcome", FIRST),
        ),
        (
            BoostEvent(
                recipient_id=STUDENT.id, question_id=FIRST, event_key=f"question-settled:{FIRST}"
            ),
            "question_boost",
            ObjectReference("post", FIRST),
        ),
        (
            DataExportEvent(recipient_id=STUDENT.id, job_id=FIRST, outcome="ready"),
            "data_export_ready",
            ObjectReference("data_export", FIRST),
        ),
        (
            DataExportEvent(recipient_id=STUDENT.id, job_id=FIRST, outcome="failed"),
            "data_export_failed",
            ObjectReference("data_export", FIRST),
        ),
    ],
)
async def test_supported_events_create_minimal_unread_notifications(
    service: NotificationService, event, kind: str, target: ObjectReference
) -> None:
    assert await service.deliver(event) is DeliveryOutcome.CREATED
    [item] = await service.list_inbox(STUDENT)
    assert item.kind == kind and item.target == target
    assert set(asdict(item)) == {"id", "kind", "target", "created_at", "read_at"}
    assert item.created_at == NOW and item.read_at is None
    assert await service.unread_count(STUDENT) == 1


async def test_preferences_apply_to_subsequent_deliveries_and_are_caller_scoped(
    service: NotificationService,
) -> None:
    await service.set_preference(STUDENT, "answers", False)
    assert {p.category: p.enabled for p in await service.get_preferences(STUDENT)} == {
        "application_status": True,
        "answers": False,
        "interest_requests": True,
        "deadlines": True,
        "moderation_outcomes": True,
        "question_boosts": True,
        "data_exports": True,
    }
    assert all(p.enabled for p in await service.get_preferences(OWNER))
    assert await service.deliver(EVENT) is DeliveryOutcome.DISABLED
    assert await service.unread_count(STUDENT) == 0
    await service.set_preference(STUDENT, "answers", True)
    assert (
        await service.deliver(AnswerEvent(recipient_id=STUDENT.id, reply_id=SECOND))
        is DeliveryOutcome.CREATED
    )


async def test_email_switch_is_separate_from_the_in_app_switch(
    service: NotificationService,
) -> None:
    assert all(p.email for p in await service.get_preferences(STUDENT))
    await service.set_email_preference(STUDENT, "answers", False)
    answers = {p.category: p for p in await service.get_preferences(STUDENT)}["answers"]
    assert (answers.enabled, answers.email) == (True, False)
    assert all(p.email for p in await service.get_preferences(OWNER))
    # Turning in-app off keeps the stored e-mail switch.
    await service.set_preference(STUDENT, "answers", False)
    answers = {p.category: p for p in await service.get_preferences(STUDENT)}["answers"]
    assert (answers.enabled, answers.email) == (False, False)


async def test_email_switch_is_validated_like_the_in_app_switch(
    service: NotificationService,
) -> None:
    with pytest.raises(ApiError) as unknown:
        await service.set_email_preference(STUDENT, "unknown", False)
    assert unknown.value.status == 422
    with pytest.raises(ApiError) as admin_only:
        await service.set_email_preference(STUDENT, "university_import_failures", False)
    assert admin_only.value.status == 403
    with pytest.raises(ApiError) as anonymous:
        await service.set_email_preference(None, "answers", False)
    assert anonymous.value.status == 401


async def test_discussion_replies_and_both_sides_of_a_submission_have_their_own_kinds() -> None:
    reply = delivery_for(
        AnswerEvent(recipient_id=STUDENT.id, reply_id=FIRST, parent_kind="discussion"), NOW
    )
    answer = delivery_for(AnswerEvent(recipient_id=STUDENT.id, reply_id=SECOND), NOW)
    assert (reply.category, reply.notification.kind) == ("answers", "reply")
    assert answer.notification.kind == "answer"
    owner, student = (
        delivery_for(
            parse_event(
                "application.submitted",
                json.dumps({"recipient_id": str(who), "application_id": str(FIRST), "side": side}),
            ),
            NOW,
        )
        for who, side in ((OWNER.id, "owner"), (STUDENT.id, "student"))
    )
    assert (owner.notification.kind, student.notification.kind) == (
        "application_received",
        "application_sent",
    )
    assert owner.category == student.category == "application_status"
    assert owner.event_key != student.event_key
    assert owner.notification.target == ObjectReference("application", FIRST)


async def test_moderation_wire_contract_and_preference(
    service: NotificationService, store: NotificationStore
) -> None:
    event = parse_event(
        "moderation.outcome",
        json.dumps(
            {
                "report_id": str(FIRST),
                "recipient_id": str(STUDENT.id),
                "outcome": "user_warned",
            }
        ),
    )
    await service.set_preference(STUDENT, "moderation_outcomes", False)
    assert await service.deliver(event) is DeliveryOutcome.DISABLED
    assert store.keys == [f"moderation:{FIRST}"]
    assert not store.rows


async def test_duplicate_concurrent_delivery_is_recipient_specific(
    service: NotificationService,
) -> None:
    results = await asyncio.gather(service.deliver(EVENT), service.deliver(EVENT))
    assert results.count(DeliveryOutcome.CREATED) == results.count(DeliveryOutcome.DUPLICATE) == 1
    assert await service.deliver(EVENT) is DeliveryOutcome.DUPLICATE
    assert (
        await service.deliver(AnswerEvent(recipient_id=OWNER.id, reply_id=FIRST))
        is DeliveryOutcome.CREATED
    )
    assert await service.unread_count(STUDENT) == await service.unread_count(OWNER) == 1


async def test_missing_and_deleted_recipients_cannot_get_notices(
    service: NotificationService, store: NotificationStore
) -> None:
    assert (
        await service.deliver(AnswerEvent(recipient_id=UUID(int=99), reply_id=FIRST))
        is DeliveryOutcome.RECIPIENT_UNAVAILABLE
    )
    assert await service.deliver(EVENT) is DeliveryOutcome.CREATED
    store.users.remove(STUDENT.id)
    store.rows.clear()
    assert await service.deliver(EVENT) is DeliveryOutcome.RECIPIENT_UNAVAILABLE
    assert not store.rows


async def test_event_identity_tracks_occurrence_and_canonical_deadline(
    service: NotificationService,
) -> None:
    first = DeadlineEvent(recipient_id=STUDENT.id, opportunity_id=FIRST, deadline_at=NOW)
    equivalent = DeadlineEvent(
        recipient_id=STUDENT.id,
        opportunity_id=FIRST,
        deadline_at=NOW.astimezone(timezone(timedelta(hours=3))),
    )
    moved = DeadlineEvent(
        recipient_id=STUDENT.id, opportunity_id=FIRST, deadline_at=NOW + timedelta(hours=1)
    )
    assert await service.deliver(first) is DeliveryOutcome.CREATED
    assert await service.deliver(equivalent) is DeliveryOutcome.DUPLICATE
    assert await service.deliver(moved) is DeliveryOutcome.CREATED
    for phase in ("sent", "accepted"):
        assert (
            await service.deliver(
                InterestEvent(recipient_id=STUDENT.id, request_id=FIRST, phase=phase)
            )
            is DeliveryOutcome.CREATED
        )
    for transition in (FIRST, SECOND):
        assert (
            await service.deliver(
                ApplicationStatusEvent(
                    recipient_id=STUDENT.id, application_id=FIRST, transition_id=transition
                )
            )
            is DeliveryOutcome.CREATED
        )


@pytest.mark.parametrize(
    ("topic", "body"),
    [
        ("unknown", {"address": PRIVATE}),
        ("board.answer_created", {"reply_id": PRIVATE, "recipient_id": str(STUDENT.id)}),
        (
            "board.answer_created",
            {"reply_id": str(FIRST), "recipient_id": str(STUDENT.id), "url": PRIVATE},
        ),
        (
            "deadline.approaching",
            {
                "recipient_id": str(STUDENT.id),
                "opportunity_id": str(FIRST),
                "deadline_at": "2026-12-06T12:00:00",
            },
        ),
        (
            "interest.changed",
            {"request_id": str(FIRST), "recipient_id": str(STUDENT.id), "phase": PRIVATE},
        ),
        (
            "moderation.outcome",
            {"report_id": str(FIRST), "recipient_id": str(STUDENT.id), "outcome": "removed"},
        ),
        (
            "moderation.outcome",
            {
                "report_id": str(FIRST),
                "recipient_id": str(STUDENT.id),
                "outcome": "user_warned",
                "reason": PRIVATE,
            },
        ),
    ],
)
def test_invalid_event_data_fails_without_exposing_input(topic: str, body: dict) -> None:
    with pytest.raises(InvalidNotificationEvent) as caught:
        parse_event(topic, json.dumps(body))
    assert PRIVATE not in str(caught.value)
    assert caught.value.__context__ is None


async def test_list_uses_newest_first_and_stable_cursor(store: NotificationStore) -> None:
    old = NotificationService(store, clock=lambda: NOW - timedelta(days=1))
    new = NotificationService(store, clock=lambda: NOW)
    await old.deliver(EVENT)
    for reply in (UUID(int=2), UUID(int=3)):
        await new.deliver(AnswerEvent(recipient_id=STUDENT.id, reply_id=reply))
    all_items = await new.list_inbox(STUDENT)
    assert all_items[-1].target.id == FIRST
    assert all_items[0].id > all_items[1].id
    [first] = await new.list_inbox(STUDENT, limit=1)
    assert (
        await new.list_inbox(STUDENT, after=NotificationCursor(first.created_at, first.id))
        == all_items[1:]
    )
    assert await new.list_inbox(OWNER) == ()


async def test_open_and_mark_read_are_idempotent(
    service: NotificationService, store: NotificationStore
) -> None:
    await service.deliver(EVENT)
    [item] = await service.list_inbox(STUDENT)
    assert await service.open_notification(STUDENT, item.id) == ObjectReference("post", FIRST)
    later = NotificationService(store, clock=lambda: NOW + timedelta(hours=1))
    assert (await later.mark_read(STUDENT, item.id)).read_at == NOW
    assert await later.deliver(EVENT) is DeliveryOutcome.DUPLICATE
    assert await later.unread_count(STUDENT) == 0


async def test_cross_user_cannot_open_or_mark_notification(service: NotificationService) -> None:
    await service.deliver(EVENT)
    [item] = await service.list_inbox(STUDENT)
    for method in (service.open_notification, service.mark_read):
        for id_to_try in (item.id, UUID(int=777)):
            with pytest.raises(ApiError) as caught:
                await method(OWNER, id_to_try)
            assert (caught.value.status, caught.value.code) == (404, "notification_not_found")
    assert await service.unread_count(STUDENT) == 1


@pytest.mark.parametrize(
    ("actor", "status"), [(None, 401), (replace(STUDENT, suspended=True), 403)]
)
async def test_all_recipient_operations_require_an_active_actor(
    service: NotificationService, store: NotificationStore, actor, status: int
) -> None:
    for operation in (
        lambda: service.list_inbox(actor),
        lambda: service.unread_count(actor),
        lambda: service.mark_read(actor, FIRST),
        lambda: service.open_notification(actor, FIRST),
        lambda: service.get_preferences(actor),
        lambda: service.set_preference(actor, "answers", False),
    ):
        with pytest.raises(ApiError) as caught:
            await operation()
        assert caught.value.status == status
    assert store.calls == 0


async def test_invalid_queries_and_preferences_do_not_reach_storage(
    service: NotificationService, store: NotificationStore
) -> None:
    for operation in (
        lambda: service.list_inbox(STUDENT, limit=101),
        lambda: service.list_inbox(STUDENT, limit=True),
        lambda: service.list_inbox(
            STUDENT, after=NotificationCursor(NOW.replace(tzinfo=None), FIRST)
        ),
        lambda: service.set_preference(STUDENT, PRIVATE, False),
        lambda: service.set_preference(STUDENT, "answers", 1),
    ):
        with pytest.raises(ApiError) as caught:
            await operation()
        assert caught.value.status == 422
        assert PRIVATE not in repr(caught.value.fields)
    assert store.calls == 0


async def test_known_rollbacks_preserve_delivery_read_and_preference_state(
    service: NotificationService, store: NotificationStore
) -> None:
    store.fail_writes = True
    with pytest.raises(NotificationWriteError) as delivery:
        await service.deliver(EVENT)
    assert not store.rows and PRIVATE not in str(delivery.value)
    assert delivery.value.__context__ is None
    store.fail_writes = False
    assert await service.deliver(EVENT) is DeliveryOutcome.CREATED
    [item] = await service.list_inbox(STUDENT)
    store.fail_writes = True
    for operation in (
        lambda: service.mark_read(STUDENT, item.id),
        lambda: service.set_preference(STUDENT, "answers", False),
    ):
        with pytest.raises(ApiError) as caught:
            await operation()
        assert caught.value.status == 503 and PRIVATE not in str(caught.value)
        assert caught.value.__context__ is None
    assert not store.preferences and await service.unread_count(STUDENT) == 1


async def test_credit_outbox_replay_and_reward_only(service, store):
    key = f"question-settled:{FIRST}"
    row = dict(
        event_key=key,
        recipient_id=STUDENT.id,
        question_id=FIRST,
        amount=10,
        boost_payout_amount=0,
        created_at=NOW,
        delivered_at=None,
    )
    # A positive combined amount is insufficient evidence of a boost payout.
    assert paid_boost_from_credit_row(row) is None
    for recipient, outcome in [
        (STUDENT, DeliveryOutcome.CREATED),
        (STUDENT, DeliveryOutcome.DUPLICATE),
        (OWNER, DeliveryOutcome.CREATED),
    ]:
        event = paid_boost_from_credit_row(
            row | {"recipient_id": recipient.id, "boost_payout_amount": 5}
        )
        assert event is not None
        wire = parse_event("boost.settled", event.model_dump_json())
        assert await service.deliver(wire) == outcome
    assert store.keys == [key, key, key]
    assert await service.unread_count(STUDENT) == await service.unread_count(OWNER) == 1


async def test_paid_boost_preference_suppression_survives_replay(service):
    event = paid_boost_from_credit_row(
        {
            "event_key": f"question-settled:{FIRST}",
            "recipient_id": STUDENT.id,
            "question_id": FIRST,
            "amount": 10,
            "boost_payout_amount": 5,
        }
    )
    assert event is not None
    await service.set_preference(STUDENT, "question_boosts", False)
    assert await service.deliver(event) == DeliveryOutcome.DISABLED
    await service.set_preference(STUDENT, "question_boosts", True)
    assert await service.deliver(event) == DeliveryOutcome.DISABLED
    assert await service.unread_count(STUDENT) == 0


@pytest.mark.parametrize(
    "key", [f"question-settled:{SECOND}", f"boost:{FIRST}", "", "question-settled:invalid"]
)
def test_credit_event_rejects_inconsistent_source_key(key):
    row = dict(
        question_id=FIRST,
        recipient_id=STUDENT.id,
        event_key=key,
        amount=5,
        boost_payout_amount=5,
        created_at=NOW,
        delivered_at=None,
    )
    with pytest.raises(InvalidNotificationEvent):
        paid_boost_from_credit_row(row)
    with pytest.raises(InvalidNotificationEvent):
        parse_event(
            "boost.settled",
            json.dumps(dict(question_id=str(FIRST), recipient_id=str(STUDENT.id), event_key=key)),
        )
