"""Dispatch moderation notices through the existing fenced notification outbox."""

import asyncio
import logging

from app.outbox import PostgresOutbox

logger = logging.getLogger(__name__)


async def deliver_moderation_notices(queue: PostgresOutbox) -> None:
    while True:
        try:
            for _ in range(20):
                if not await queue.process_notification(("moderation.outcome",)):
                    break
        except Exception as error:  # noqa: BLE001 - continue polling without logging private data
            logger.error("moderation delivery failed: %s", type(error).__name__)
        await asyncio.sleep(2)
