"""Review-only deadline producer for qualifying pending applications."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import AsyncSession
from app.notifications.events import DeadlineEvent
from app.outbox import enqueue_notification

DEADLINE_TOPIC = "deadline.approaching"
WINDOW = timedelta(hours=48)
_BATCH = 50

# A draft audience for acceptance review. Keep out of the automated worker
# until the team agrees on the audience and reminders after rescheduling.
_ELIGIBLE = """
    FROM applications AS a
    JOIN opportunities AS o ON o.id=a.opportunity_id
    JOIN users AS u ON u.id=a.student_id
    WHERE a.status IN ('submitted','under_review') AND o.status='open'
      AND o.published_at IS NOT NULL
      AND u.role='student' AND u.verified_at IS NOT NULL AND u.suspended_at IS NULL
"""


@dataclass(frozen=True)
class DeadlinePage:
    next_after: UUID | None
    eligible_occurrences: int


def approaching(deadline: datetime, now: datetime) -> bool:
    return timedelta(0) < deadline - now <= WINDOW


async def current_deadline(db: AsyncSession, event: DeadlineEvent) -> bool:
    """Run with the recipient locked. Fence lifecycle changes up to commit."""
    deadline = await db.scalar(
        text(
            """
            SELECT o.deadline
        """
            + _ELIGIBLE
            + """
            AND a.student_id=:recipient AND o.id=:opportunity AND o.deadline=:deadline
            FOR SHARE OF a,o NOWAIT
        """
        ),
        {
            "recipient": event.recipient_id,
            "opportunity": event.opportunity_id,
            "deadline": event.deadline_at,
        },
    )
    if deadline is None:
        return False
    now = await db.scalar(text("SELECT clock_timestamp()"))
    return approaching(deadline, now)


async def scan_deadlines(
    sessions: async_sessionmaker[AsyncSession],
    *,
    after: UUID | None = None,
) -> DeadlinePage:
    """One bounded keyset page. Retry a failed page with the same cursor."""
    async with sessions.begin() as db:
        candidates = (
            (
                await db.execute(
                    text(
                        """
                SELECT a.id, a.student_id, o.id AS opportunity_id, o.deadline
            """
                        + _ELIGIBLE
                        + """
                AND (CAST(:after AS uuid) IS NULL OR a.id>:after)
                AND o.deadline>statement_timestamp()
                AND o.deadline<=statement_timestamp()+interval '48 hours'
                ORDER BY a.id LIMIT :limit
            """
                    ),
                    {"after": after, "limit": _BATCH},
                )
            )
            .mappings()
            .all()
        )
    eligible = 0
    for row in candidates:
        event = DeadlineEvent(
            recipient_id=row["student_id"],
            opportunity_id=row["opportunity_id"],
            deadline_at=row["deadline"].astimezone(UTC),
        )
        async with sessions.begin() as db:
            # User first, like account deletion and notification delivery.
            await db.execute(
                text("SELECT id FROM users WHERE id=:id FOR UPDATE"),
                {"id": event.recipient_id},
            )
            if await current_deadline(db, event):
                await enqueue_notification(db, DEADLINE_TOPIC, event.model_dump_json())
                eligible += 1
    return DeadlinePage(candidates[-1]["id"] if len(candidates) == _BATCH else None, eligible)
