"""Recoverable private CV file cleanup (FR-09, FR-19, NFR-18).

The worker processes one durable recovery record per iteration.

Filesystem deletion occurs while the corresponding database
recovery record remains locked.

A failed database commit after physical deletion is recoverable
because deleting an already missing private file is idempotent.
"""

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from app.profiles.cv_repository import CvRepository
from app.profiles.cv_service import CvTransactionFactory
from app.profiles.cv_storage import PrivateCvStorage

CvCleanupOutcome = Literal[
    "idle",
    "deleted",
    "retry_scheduled",
    "exhausted",
]


class CvCleanupWorker:
    """Process durable private CV file recovery records."""

    def __init__(
        self,
        *,
        transactions: CvTransactionFactory,
        storage: PrivateCvStorage,
        retry_delay: timedelta,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if retry_delay <= timedelta(0):
            raise ValueError("Cleanup retry delay must be positive.")

        self._transactions = transactions
        self._storage = storage
        self._retry_delay = retry_delay
        self._clock = clock

    async def _now(
        self,
        repository: CvRepository,
    ) -> datetime:
        """Use an injected test clock or the authoritative database clock."""
        if self._clock is not None:
            return self._clock()

        return await repository.current_time()

    async def _delete_private_file(
        self,
        storage_key: UUID,
    ) -> None:
        """Delete a private file without blocking the event loop.

        Cancellation must not release the surrounding database
        transaction while filesystem deletion is still running.
        """

        task = asyncio.create_task(
            asyncio.to_thread(
                self._storage.delete,
                storage_key,
            ),
        )

        try:
            await asyncio.shield(task)

        except asyncio.CancelledError:
            # Cancelling a coroutine does not forcibly terminate
            # an already running filesystem worker thread.
            #
            # Wait for deletion to finish before the surrounding
            # transaction releases its recovery-record lock.

            while not task.done():
                try:
                    await asyncio.shield(task)

                except asyncio.CancelledError:
                    continue

                except Exception:
                    break

            if not task.cancelled():
                task.exception()

            raise

    async def run_once(self) -> CvCleanupOutcome:
        """Process at most one eligible private file recovery record.

        The transaction factory must commit on normal exit and
        roll back on exceptional exit.

        Recovery records are removed only after successful
        physical deletion.

        Expected filesystem failures advance the durable retry
        state. Unexpected implementation and database errors
        propagate to the caller.
        """

        async with self._transactions() as repository:
            claim_time = await self._now(repository)

            intent = await repository.claim_due_cleanup(
                now=claim_time,
            )

            if intent is None:
                return "idle"

            # Defend against an invalid repository implementation.
            # The SQL repository must additionally guarantee that
            # a claimed storage key is not an active CV.
            if not intent.eligible_for_cleanup(claim_time):
                raise RuntimeError("Repository returned an ineligible cleanup record.")

            try:
                await self._delete_private_file(
                    intent.storage_key,
                )

            except FileNotFoundError:
                # Repeated deletion is safe.
                #
                # A previous cleanup may have removed the file
                # before its database transaction committed.
                pass

            except OSError:
                # Do not log raw filesystem exceptions, which may
                # contain private paths or other sensitive details.

                failure_time = max(
                    claim_time,
                    await self._now(repository),
                )

                updated = intent.after_failure(
                    now=failure_time,
                    retry_delay=self._retry_delay,
                )

                await repository.save_cleanup_failure(
                    updated,
                )

                if updated.exhausted:
                    return "exhausted"

                return "retry_scheduled"

            await repository.complete_cleanup(
                intent.storage_key,
            )

            return "deleted"
