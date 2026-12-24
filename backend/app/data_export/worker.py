"""The worker of the data export (#253): a background job of the API process.

Each pass removes the files that expired, builds the zip of each claimed job, and delivers
the notices "your data export is ready" / "failed" from the shared outbox. Several API
processes can run it at once: a claim takes one job with ``SKIP LOCKED`` and a lease. The
log names only the type of an error: its details could hold a user's data.
"""

import asyncio
import logging

from app.data_export.jobs import TOPIC, JobClaim, SqlExportJobs
from app.data_export.service import DataExportService
from app.errors import ApiError
from app.outbox import PostgresOutbox

logger = logging.getLogger(__name__)

INTERVAL_S = 2.0
JOBS_PER_PASS = 5
NOTICES_PER_PASS = 20


class ExportWorker:
    def __init__(
        self, jobs: SqlExportJobs, service: DataExportService, outbox: PostgresOutbox
    ) -> None:
        self._jobs = jobs
        self._service = service
        self._outbox = outbox

    async def run_once(self) -> int:
        """One pass; the number of jobs it built or failed."""
        await self._jobs.expire()
        handled = 0
        for _ in range(JOBS_PER_PASS):
            claim = await self._jobs.claim()
            if claim is None:
                break
            await self._handle(claim)
            handled += 1
        for _ in range(NOTICES_PER_PASS):
            if not await self._outbox.process_notification((TOPIC,)):
                break
        return handled

    async def _handle(self, claim: JobClaim) -> None:
        try:
            archive = await self._service.build(claim.user)
        except Exception as error:  # noqa: BLE001 - every failure is tried again or reported
            # A too large export stays too large: no second attempt.
            final = isinstance(error, ApiError) and error.code == "export_too_large"
            logger.error("data export attempt %d failed: %s", claim.attempt, type(error).__name__)
            await self._jobs.fail(claim, final=final)
            return
        if not await self._jobs.complete(claim, archive.filename, archive.content):
            logger.warning("data export finished after its lease ended; the result is dropped")

    async def run(self) -> None:
        while True:
            try:
                await self.run_once()
            except Exception as error:  # noqa: BLE001 - the lease recovers a lost job
                logger.error("data export pass failed: %s", type(error).__name__)
            await asyncio.sleep(INTERVAL_S)
