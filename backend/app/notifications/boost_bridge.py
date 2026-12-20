"""Consume settlements from the authoritative WBS-11.1 outbox."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.notifications.events import paid_boost_from_credit_row
from app.outbox import enqueue_notification

# Leave malformed rows pending for credits-owner investigation without blocking later payouts.
_PENDING = text("""
    SELECT event_key,recipient_id,question_id,amount,boost_payout_amount
    FROM credit_notification_outbox
    WHERE delivered_at IS NULL AND boost_payout_amount > 0
      AND event_key = 'question-settled:' || question_id::text
    ORDER BY created_at,event_key LIMIT 1 FOR UPDATE SKIP LOCKED
""")
_ACK = text("""
    UPDATE credit_notification_outbox SET delivered_at=clock_timestamp()
    WHERE event_key=:key AND delivered_at IS NULL RETURNING event_key
""")


async def forward_paid_boost(sessions: async_sessionmaker[AsyncSession]) -> bool:
    """Atomically hand off one paid boost. Reward-only settlements stay with credits."""
    async with sessions.begin() as db:
        row = (await db.execute(_PENDING)).mappings().one_or_none()
        if row is None:
            return False
        event = paid_boost_from_credit_row(row)
        if event is None:
            return False
        # Erasure can hold the user lock while inspecting credit rows. Use NOWAIT
        # so the worker retries without waiting in the opposite lock order.
        await db.execute(
            text("SELECT id FROM users WHERE id=:id FOR KEY SHARE NOWAIT"),
            {"id": event.recipient_id},
        )
        await enqueue_notification(db, "boost.settled", event.model_dump_json())
        if await db.scalar(_ACK, {"key": row["event_key"]}) != row["event_key"]:
            raise RuntimeError("Could not acknowledge the credit settlement.")
        return True
