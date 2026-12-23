"""Stored AI usage records for the admin dashboard (#231; #83, FR-14, FR-15, UC-19).

The backend writes the records of ``app.ai.usage.recorder`` to the ``ai_usage`` table every
few seconds, and ``usage_reader`` returns the records of the last 30 days. A record has counts
only: no user ID, prompt or answer (NFR-07), so account deletion has nothing to remove here.

Only the AI calls of the backend process are stored. The university import agent and the
Discovery service run in their own processes and are not counted.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.ai.usage import Recorded, Usage, UsageRecorder, recorder

logger = logging.getLogger("app.ai.usage_store")

FLUSH_INTERVAL_S = 10
WINDOW = timedelta(days=30)  # what the dashboard shows
KEEP = timedelta(days=90)  # older rows are deleted


@dataclass(frozen=True)
class UsageWindow:
    """The records of one reporting window; the same fields as ``UsageSnapshot`` of #220."""

    starts_at: datetime
    ends_at: datetime
    records: tuple[Usage, ...]


class PostgresUsageStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def write(self, records: Sequence[Recorded], *, forget_before: datetime) -> None:
        """Insert the records and delete the rows older than ``forget_before``, in one
        transaction."""
        rows = [
            {
                "occurred_at": occurred_at,
                "feature": usage.feature,
                "kind": usage.kind,
                "model": usage.model,
                "prompt_tokens": usage.prompt_tokens,
                "completion_tokens": usage.completion_tokens,
                "attempts": usage.attempts,
                "seconds": usage.seconds,
                "ok": usage.ok,
            }
            for occurred_at, usage in records
        ]
        async with self.engine.begin() as db:
            if rows:
                await db.execute(
                    text(
                        "INSERT INTO ai_usage (occurred_at, feature, kind, model, prompt_tokens, "
                        "completion_tokens, attempts, seconds, ok) VALUES (:occurred_at, "
                        ":feature, :kind, :model, :prompt_tokens, :completion_tokens, "
                        ":attempts, :seconds, :ok)"
                    ),
                    rows,
                )
            await db.execute(
                text("DELETE FROM ai_usage WHERE occurred_at < :before"),
                {"before": forget_before},
            )

    async def read(self, starts_at: datetime, ends_at: datetime) -> list[Usage]:
        async with self.engine.connect() as db:
            result = await db.execute(
                text(
                    "SELECT feature, kind, model, prompt_tokens, completion_tokens, attempts, "
                    "seconds, ok FROM ai_usage WHERE occurred_at >= :starts_at "
                    "AND occurred_at < :ends_at ORDER BY occurred_at, id"
                ),
                {"starts_at": starts_at, "ends_at": ends_at},
            )
            return [Usage(**row) for row in result.mappings()]


def usage_reader(
    store: PostgresUsageStore,
    *,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    window: timedelta = WINDOW,
) -> Callable[[], Awaitable[UsageWindow]]:
    """The reader of the dashboard: the records of the last ``window``."""

    async def read() -> UsageWindow:
        ends_at = now()
        starts_at = ends_at - window
        return UsageWindow(starts_at, ends_at, tuple(await store.read(starts_at, ends_at)))

    return read


async def flush_usage(
    store: PostgresUsageStore,
    pending: UsageRecorder = recorder,
    *,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    """Write the waiting records; returns how many were written. On a failure the records go
    back to the recorder for the next round, and only the type of the error is logged."""
    records = pending.take()
    if not records:
        return 0
    try:
        await store.write(records, forget_before=now() - KEEP)
    except Exception as error:  # noqa: BLE001 - a usage record never breaks the backend
        pending.put_back(records)
        logger.error("AI usage store failed: %s", type(error).__name__)
        return 0
    return len(records)


async def store_usage(
    store: PostgresUsageStore,
    pending: UsageRecorder = recorder,
    *,
    interval_s: float | None = None,
) -> None:
    """The background job of the backend. The recorder keeps records only while it runs; at
    the end it writes what is left once."""
    pending.start()
    try:
        while True:
            await asyncio.sleep(FLUSH_INTERVAL_S if interval_s is None else interval_s)
            await flush_usage(store, pending)
    finally:
        try:
            # flush_usage logs and swallows store errors, so shutdown always goes on.
            await asyncio.shield(flush_usage(store, pending))
        finally:
            pending.stop()
