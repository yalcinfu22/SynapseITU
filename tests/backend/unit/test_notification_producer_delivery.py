from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from app import delivery_worker, outbox
from app.notifications import boost_bridge, deadlines
from app.notifications.events import (
    DeadlineEvent,
    InvalidNotificationEvent,
    ModerationEvent,
    delivery_for,
    parse_event,
)
from app.notifications.models import DeliveryOutcome
from app.outbox import Claim, PostgresOutbox

RECIPIENT = UUID(int=1)
TARGET = UUID(int=2)
NOW = datetime(2026, 12, 8, 12, tzinfo=UTC)


class Sessions:
    def __init__(self, db):
        self.db = db
        self.committed = False

    @asynccontextmanager
    async def begin(self):
        yield self.db
        self.committed = True


@pytest.mark.parametrize(
    ("seconds", "within"), [(0, False), (1, True), (172800, True), (172801, False)]
)
def test_deadline_window_and_timezone_stable_identity(seconds, within):
    deadline = NOW + timedelta(seconds=seconds)
    assert deadlines.approaching(deadline, NOW) is within
    event = DeadlineEvent(recipient_id=RECIPIENT, opportunity_id=TARGET, deadline_at=deadline)
    local = event.model_copy(
        update={"deadline_at": deadline.astimezone(timezone(timedelta(hours=3)))}
    )
    assert delivery_for(event, NOW).event_key == delivery_for(local, NOW).event_key


@pytest.mark.parametrize("eligible", [True, False])
async def test_deadline_dispatch_requires_live_check_and_preserves_fencing(monkeypatch, eligible):
    deadline = DeadlineEvent(recipient_id=RECIPIENT, opportunity_id=TARGET, deadline_at=NOW)
    queue = PostgresOutbox(Sessions(SimpleNamespace(execute=AsyncMock())))
    claim = Claim("key", UUID(int=3), "deadline.approaching", deadline.model_dump_json())
    monkeypatch.setattr(queue, "claim", AsyncMock(return_value=claim))
    monkeypatch.setattr(queue, "_owned", AsyncMock(return_value=True))
    monkeypatch.setattr(queue, "_finish", AsyncMock())
    record = AsyncMock(return_value=DeliveryOutcome.CREATED)
    monkeypatch.setattr(outbox, "record_delivery", record)

    assert not await queue.process_notification(("deadline.approaching",))
    queue.claim.assert_not_awaited()

    check = AsyncMock(return_value=eligible)
    assert await queue.process_notification(("deadline.approaching",), deadline_check=check)
    check.assert_awaited_once_with(queue.sessions.db, deadline)
    queue._finish.assert_awaited_once_with(
        queue.sessions.db, "key", "created" if eligible else "handled"
    )
    assert record.await_count == int(eligible)


@pytest.mark.parametrize("outcome", [DeliveryOutcome.CREATED, DeliveryOutcome.DISABLED])
async def test_moderation_consumer_keeps_preference_outcome(monkeypatch, outcome):
    event = ModerationEvent(recipient_id=RECIPIENT, report_id=TARGET, outcome="user_warned")
    queue = PostgresOutbox(Sessions(SimpleNamespace(execute=AsyncMock())))
    claim = Claim(
        "key",
        UUID(int=4),
        "moderation.outcome",
        event.model_dump_json(),
    )
    monkeypatch.setattr(queue, "claim", AsyncMock(return_value=claim))
    monkeypatch.setattr(queue, "_owned", AsyncMock(return_value=True))
    monkeypatch.setattr(queue, "_finish", AsyncMock())
    record = AsyncMock(return_value=outcome)
    monkeypatch.setattr(outbox, "record_delivery", record)
    assert await queue.process_notification(("moderation.outcome",))
    delivery = record.await_args.args[1]
    assert delivery.recipient_id == RECIPIENT and delivery.event_key == f"moderation:{TARGET}"
    assert delivery.category == "moderation_outcomes"
    queue._finish.assert_awaited_once_with(queue.sessions.db, "key", outcome.value)


def credit_row(payout: object) -> dict[str, object]:
    return {
        "event_key": f"question-settled:{TARGET}",
        "recipient_id": RECIPIENT,
        "question_id": TARGET,
        "amount": 10,
        "boost_payout_amount": payout,
    }


def credit_sessions(row):
    result = SimpleNamespace(mappings=lambda: SimpleNamespace(one_or_none=lambda: row))
    return Sessions(
        SimpleNamespace(
            execute=AsyncMock(return_value=result),
            scalar=AsyncMock(return_value=f"question-settled:{TARGET}"),
        )
    )


@pytest.mark.parametrize("payout", [None, 0, 5])
async def test_boost_bridge_uses_payout_and_acks_reward_only(monkeypatch, payout):
    row = credit_row(payout) if payout is not None else None
    sessions = credit_sessions(row)
    enqueue = AsyncMock()
    monkeypatch.setattr(boost_bridge, "enqueue_notification", enqueue)

    assert await boost_bridge.forward_paid_boost(sessions) is (row is not None)
    db = sessions.db
    query = str(db.execute.await_args_list[0].args[0])
    assert "boost_payout_amount" in query and "SKIP LOCKED" in query
    assert "credit_entries" not in query
    if payout:
        enqueue.assert_awaited_once()
        session, topic, payload = enqueue.await_args.args
        event = parse_event(topic, payload)
        assert session is db and (event.recipient_id, event.event_key) == (
            RECIPIENT,
            row["event_key"],
        )
    else:
        enqueue.assert_not_awaited()
        assert db.execute.await_count == 1
    if row:
        db.scalar.assert_awaited_once()
        assert db.scalar.await_args.args[1] == {"key": row["event_key"]}
    else:
        db.scalar.assert_not_awaited()


@pytest.mark.parametrize(
    "changes",
    [
        {"boost_payout_amount": True},
        {"boost_payout_amount": -1},
        {"boost_payout_amount": 11},
        {"boost_payout_amount": "5"},
        {"boost_payout_amount": None},
        {"amount": 0},
        {"amount": False},
        {"event_key": f"question-settled:{RECIPIENT}"},
        {"recipient_id": None},
    ],
)
async def test_invalid_credit_settlement_never_enqueues_or_acknowledges(monkeypatch, changes):
    sessions = credit_sessions(credit_row(0) | changes)
    enqueue = AsyncMock()
    monkeypatch.setattr(boost_bridge, "enqueue_notification", enqueue)

    with pytest.raises(InvalidNotificationEvent):
        await boost_bridge.forward_paid_boost(sessions)
    assert not sessions.committed
    enqueue.assert_not_awaited()
    sessions.db.scalar.assert_not_awaited()


async def test_boost_handoff_failure_does_not_ack(monkeypatch):
    sessions = credit_sessions(credit_row(5))
    monkeypatch.setattr(
        boost_bridge, "enqueue_notification", AsyncMock(side_effect=ValueError("conflict"))
    )
    with pytest.raises(ValueError, match="conflict"):
        await boost_bridge.forward_paid_boost(sessions)
    assert not sessions.committed
    sessions.db.scalar.assert_not_awaited()


@pytest.mark.parametrize("ack_fails", [False, True])
async def test_failed_credit_ack_rolls_back_handoff_and_is_retryable(monkeypatch, ack_fails):
    row = credit_row(5)
    db = credit_sessions(row).db
    committed = set()
    staged = set()

    @asynccontextmanager
    async def transaction():
        try:
            yield db
        except Exception:
            staged.clear()
            raise
        else:
            committed.update(staged)
            staged.clear()

    async def stage(session, topic, payload):
        assert session is db
        event = parse_event(topic, payload)
        staged.add((event.recipient_id, event.event_key))

    monkeypatch.setattr(boost_bridge, "enqueue_notification", stage)
    sessions = SimpleNamespace(begin=transaction)
    if ack_fails:
        db.scalar.side_effect = RuntimeError("ack failed")
    else:
        db.scalar.return_value = None
    with pytest.raises(RuntimeError):
        await boost_bridge.forward_paid_boost(sessions)
    assert not staged and not committed

    db.scalar.side_effect = None
    db.scalar.return_value = row["event_key"]
    # Re-driving the same source identity is idempotent at the durable handoff.
    assert await boost_bridge.forward_paid_boost(sessions)
    assert await boost_bridge.forward_paid_boost(sessions)
    assert committed == {(RECIPIENT, row["event_key"])}


async def test_worker_only_reads_credit_outbox_on_explicit_opt_in(monkeypatch):
    queue = AsyncMock()
    queue.process_notification.return_value = False
    forward = AsyncMock()
    monkeypatch.setattr(delivery_worker, "PostgresOutbox", lambda _: queue)
    monkeypatch.setattr(delivery_worker, "forward_paid_boost", forward)
    await delivery_worker.process_once(
        None, b"synthetic", AsyncMock(), origin="https://example.test", deadlines=False
    )
    forward.assert_not_awaited()
    await delivery_worker.process_once(
        None,
        b"synthetic",
        AsyncMock(),
        origin="https://example.test",
        paid_boosts=True,
        deadlines=False,
    )
    forward.assert_awaited_once()
    queue.process_notification.assert_awaited_with(("boost.settled",))
