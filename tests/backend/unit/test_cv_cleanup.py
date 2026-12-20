"""Private CV file cleanup, retry and cancellation invariants."""

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from threading import Event, get_ident
from uuid import uuid4

import pytest

from app.profiles.cv_cleanup import CvCleanupWorker
from app.profiles.cv_repository import (
    MAX_CLEANUP_ATTEMPTS,
    CvFileIntent,
)

NOW = datetime(
    2026,
    12,
    8,
    12,
    0,
    tzinfo=UTC,
)

RETRY_DELAY = timedelta(minutes=1)

PDF = b"%PDF-1.7 synthetic private document"


class Harness:
    """Simulate cleanup transactions and nontransactional storage."""

    def __init__(self):
        self.now = NOW
        self.intent = None
        self.files = {}

        self.events = []
        self.active_transaction = False

        self.fail_commit = False
        self.delete_error = None
        self.return_ineligible = False

        self.delete_thread = None
        self.delete_started = None
        self.delete_release = None

    @asynccontextmanager
    async def transaction(self):
        assert not self.active_transaction

        self.active_transaction = True

        previous_intent = self.intent

        self.events.append("begin")

        try:
            yield self

            if self.fail_commit:
                raise RuntimeError("Commit failed.")

        except BaseException:
            self.intent = previous_intent

            self.events.append("rollback")

            raise

        else:
            self.events.append("commit")

        finally:
            self.active_transaction = False

    async def current_time(self):
        """Return the authoritative repository clock."""
        assert self.active_transaction

        return self.now

    async def claim_due_cleanup(self, *, now):
        assert self.active_transaction

        self.events.append("claim")

        if self.intent is None:
            return None

        if self.return_ineligible:
            return self.intent

        if not self.intent.eligible_for_cleanup(now):
            return None

        return self.intent

    async def complete_cleanup(self, storage_key):
        assert self.active_transaction
        assert self.intent is not None

        assert self.intent.storage_key == storage_key
        assert storage_key not in self.files

        self.events.append("complete")

        self.intent = None

    async def save_cleanup_failure(self, intent):
        assert self.active_transaction
        assert self.intent is not None

        assert intent.storage_key == self.intent.storage_key
        assert intent.purpose == self.intent.purpose
        assert intent.owner_id == self.intent.owner_id

        assert intent.failed_attempts == self.intent.failed_attempts + 1

        self.events.append("save_failure")

        self.intent = intent

    def store(self, key, content):
        self.files[key] = content

    def read(self, key):
        return self.files[key]

    def delete(self, key):
        assert self.active_transaction

        self.events.append("delete")

        self.delete_thread = get_ident()

        if self.delete_started is not None:
            self.delete_started.set()

        if self.delete_release is not None and not self.delete_release.wait(timeout=5):
            raise RuntimeError("Cleanup test timed out.")

        if self.delete_error is not None:
            raise self.delete_error

        self.files.pop(key, None)

    def queue(
        self,
        *,
        purpose="retired_document",
        due_at=NOW,
        failed_attempts=0,
        file_exists=True,
    ):
        intent = CvFileIntent(
            storage_key=uuid4(),
            owner_id=uuid4(),
            purpose=purpose,
            due_at=due_at,
            failed_attempts=failed_attempts,
        )

        self.intent = intent

        if file_exists:
            self.files[intent.storage_key] = PDF

        return intent


@pytest.fixture
def harness():
    return Harness()


@pytest.fixture
def worker(harness):
    return CvCleanupWorker(
        transactions=harness.transaction,
        storage=harness,
        retry_delay=RETRY_DELAY,
        clock=lambda: harness.now,
    )


@pytest.mark.parametrize(
    "state",
    [
        "empty",
        "not_due",
        "exhausted",
    ],
)
async def test_no_eligible_cleanup_does_not_touch_storage(
    worker,
    harness,
    state,
):
    if state == "not_due":
        harness.queue(
            purpose="staged_upload",
            due_at=NOW + RETRY_DELAY,
        )

    elif state == "exhausted":
        harness.queue(
            failed_attempts=MAX_CLEANUP_ATTEMPTS,
        )

    original_intent = harness.intent
    original_files = harness.files.copy()

    result = await worker.run_once()

    assert result == "idle"

    assert harness.intent == original_intent
    assert harness.files == original_files

    assert harness.events == [
        "begin",
        "claim",
        "commit",
    ]


@pytest.mark.parametrize(
    "purpose",
    [
        "staged_upload",
        "retired_document",
    ],
)
async def test_due_cleanup_removes_private_file_and_intent(
    worker,
    harness,
    purpose,
):
    intent = harness.queue(purpose=purpose)

    result = await worker.run_once()

    assert result == "deleted"

    assert intent.storage_key not in harness.files
    assert harness.intent is None

    assert harness.events == [
        "begin",
        "claim",
        "delete",
        "complete",
        "commit",
    ]


async def test_missing_file_counts_as_successful_cleanup(
    worker,
    harness,
):
    harness.queue(file_exists=False)

    harness.delete_error = FileNotFoundError(
        "Private file is already absent.",
    )

    assert await worker.run_once() == "deleted"

    assert harness.intent is None
    assert harness.files == {}


async def test_cleanup_failure_preserves_file_and_schedules_retry(
    worker,
    harness,
):
    original = harness.queue()

    harness.delete_error = PermissionError(
        "Private storage unavailable.",
    )

    result = await worker.run_once()

    assert result == "retry_scheduled"

    assert harness.files[original.storage_key] == PDF

    updated = harness.intent

    assert updated.storage_key == original.storage_key
    assert updated.purpose == original.purpose

    assert updated.failed_attempts == 1
    assert updated.due_at == NOW + RETRY_DELAY

    assert harness.events == [
        "begin",
        "claim",
        "delete",
        "save_failure",
        "commit",
    ]


async def test_final_cleanup_failure_retains_exhausted_record(
    worker,
    harness,
):
    original = harness.queue(
        failed_attempts=MAX_CLEANUP_ATTEMPTS - 1,
    )

    harness.delete_error = OSError(
        "Private storage unavailable.",
    )

    assert await worker.run_once() == "exhausted"

    assert harness.intent.exhausted

    assert harness.intent.failed_attempts == MAX_CLEANUP_ATTEMPTS

    assert harness.files[original.storage_key] == PDF

    harness.now += timedelta(days=1)

    assert await worker.run_once() == "idle"

    assert harness.events.count("delete") == 1


async def test_retry_cannot_run_early_and_can_later_succeed(
    worker,
    harness,
):
    original = harness.queue()

    harness.delete_error = OSError(
        "Temporary private storage failure.",
    )

    assert await worker.run_once() == "retry_scheduled"

    assert await worker.run_once() == "idle"

    assert harness.events.count("delete") == 1

    harness.now += RETRY_DELAY
    harness.delete_error = None

    assert await worker.run_once() == "deleted"

    assert harness.intent is None
    assert original.storage_key not in harness.files

    assert harness.events.count("delete") == 2


async def test_commit_failure_after_deletion_is_recoverable(
    worker,
    harness,
):
    original = harness.queue()

    harness.fail_commit = True

    with pytest.raises(RuntimeError, match="Commit failed"):
        await worker.run_once()

    # Database rollback restores the recovery record.
    assert harness.intent == original

    # Filesystem deletion cannot be rolled back.
    assert original.storage_key not in harness.files

    harness.fail_commit = False

    # Repeating deletion is safe because storage is idempotent.
    assert await worker.run_once() == "deleted"

    assert harness.intent is None


async def test_commit_failure_preserves_original_retry_state(
    worker,
    harness,
):
    original = harness.queue()

    harness.fail_commit = True

    harness.delete_error = OSError(
        "Temporary storage failure.",
    )

    with pytest.raises(RuntimeError, match="Commit failed"):
        await worker.run_once()

    assert harness.intent == original

    assert harness.intent.failed_attempts == 0
    assert original.storage_key in harness.files


async def test_unexpected_programming_error_is_not_swallowed(
    worker,
    harness,
):
    original = harness.queue()

    harness.delete_error = RuntimeError(
        "Unexpected implementation error.",
    )

    with pytest.raises(
        RuntimeError,
        match="Unexpected implementation error",
    ):
        await worker.run_once()

    assert harness.intent == original

    assert "save_failure" not in harness.events
    assert "rollback" in harness.events


async def test_ineligible_repository_claim_is_rejected(
    worker,
    harness,
):
    original = harness.queue(
        purpose="staged_upload",
        due_at=NOW + RETRY_DELAY,
    )

    harness.return_ineligible = True

    with pytest.raises(
        RuntimeError,
        match="ineligible",
    ):
        await worker.run_once()

    assert harness.intent == original

    assert original.storage_key in harness.files
    assert "delete" not in harness.events


async def test_filesystem_deletion_runs_off_event_loop(
    worker,
    harness,
):
    harness.queue()

    event_loop_thread = get_ident()

    assert await worker.run_once() == "deleted"

    assert harness.delete_thread is not None
    assert harness.delete_thread != event_loop_thread


@pytest.mark.parametrize(
    "repeated_cancellation",
    [
        False,
        True,
    ],
)
async def test_cancellation_keeps_lock_until_deletion_finishes(
    worker,
    harness,
    repeated_cancellation,
):
    original = harness.queue()

    harness.delete_started = Event()
    harness.delete_release = Event()

    task = asyncio.create_task(
        worker.run_once(),
    )

    try:
        started = await asyncio.to_thread(
            harness.delete_started.wait,
            5,
        )

        assert started
        assert harness.active_transaction

        task.cancel()

        await asyncio.sleep(0)

        assert not task.done()
        assert harness.active_transaction

        if repeated_cancellation:
            task.cancel()

            await asyncio.sleep(0)

            assert not task.done()
            assert harness.active_transaction

    finally:
        harness.delete_release.set()

    with pytest.raises(asyncio.CancelledError):
        await task

    assert not harness.active_transaction

    # Cancellation rolls back the recovery-record transaction.
    assert harness.intent == original

    # The already-started deletion has finished.
    assert original.storage_key not in harness.files

    harness.delete_started = None
    harness.delete_release = None

    # A future cleanup iteration safely completes the record.
    assert await worker.run_once() == "deleted"

    assert harness.intent is None


@pytest.mark.parametrize(
    "delay",
    [
        timedelta(0),
        timedelta(seconds=-1),
    ],
)
def test_retry_delay_must_be_positive(
    harness,
    delay,
):
    with pytest.raises(ValueError):
        CvCleanupWorker(
            transactions=harness.transaction,
            storage=harness,
            retry_delay=delay,
        )


async def test_cleanup_does_not_log_private_storage_details(
    worker,
    harness,
    caplog,
):
    original = harness.queue()

    secret = "synthetic-private-student-information"

    harness.delete_error = OSError(secret)

    assert await worker.run_once() == "retry_scheduled"

    assert secret not in caplog.text
    assert str(original.storage_key) not in caplog.text


async def test_default_clock_uses_repository_time(
    harness,
):
    """Default cleanup eligibility and retries use repository time."""

    intent = harness.queue(
        purpose="staged_upload",
        due_at=NOW + RETRY_DELAY,
    )

    worker = CvCleanupWorker(
        transactions=harness.transaction,
        storage=harness,
        retry_delay=RETRY_DELAY,
    )

    # The authoritative clock has not reached the deadline.
    assert await worker.run_once() == "idle"

    assert intent.storage_key in harness.files
    assert harness.intent == intent

    # Advance the repository clock to the cleanup deadline.
    harness.now += RETRY_DELAY

    harness.delete_error = OSError(
        "Temporary private storage failure.",
    )

    assert await worker.run_once() == "retry_scheduled"

    assert harness.intent.failed_attempts == 1
    assert harness.intent.due_at == harness.now + RETRY_DELAY

    assert intent.storage_key in harness.files

    # The newly scheduled retry must not execute prematurely.
    assert await worker.run_once() == "idle"

    # Advance the repository clock to the retry deadline.
    harness.now += RETRY_DELAY
    harness.delete_error = None

    assert await worker.run_once() == "deleted"

    assert intent.storage_key not in harness.files
    assert harness.intent is None
