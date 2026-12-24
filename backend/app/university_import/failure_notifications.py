"""Deliver only the university-import topic through the shared fenced outbox."""

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.outbox import PostgresOutbox

logger = logging.getLogger(__name__)
TOPICS = ("university_import.failed",)


async def deliver_import_failure_notices(sessions: async_sessionmaker[AsyncSession]) -> None:
    outbox = PostgresOutbox(sessions)
    while True:
        try:
            for _ in range(20):
                if not await outbox.process_notification(TOPICS):
                    break
        except Exception as error:  # noqa: BLE001 - recover leases, never log payloads
            logger.error("University import notice delivery failed: %s", type(error).__name__)
        await asyncio.sleep(2)
