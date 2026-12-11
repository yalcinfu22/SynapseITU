"""Private CV lifecycle and transaction orchestration tests."""

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from threading import Event, get_ident
from uuid import uuid4

import pytest

from app.profiles.cv_consent import (
    CvConsentError,
    CvConsentPolicy,
    CvConsentRequest,
)
from app.profiles.cv_pdf import CvPdfError
from app.profiles.cv_repository import CvFileIntent
from app.profiles.cv_service import (
    CvDocumentService,
    CvUploadExpired,
)
from app.profiles.service import ProfileAccessDenied

PDF = b"%PDF-1.7 example student CV"

NOW = datetime(
    2026,
    12,
    8,
    12,
    0,
    tzinfo=UTC,
)

UPLOAD_WINDOW = timedelta(minutes=5)


class Harness:
    """In-memory transaction, extraction and storage test double."""

    def __init__(self):
        self.student = uuid4()
        self.now = NOW

        self.allowed = True
        self.active_transaction = False
        self.transaction_count = 0

        self.current = None
        self.intents = {}
        self.files = {}

        self.events = []

        self.fail_extraction = False
        self.fail_storage = False
        self.fail_activation = False
        self.fail_commit = None

        self.revoke_after_extraction = False
        self.expire_during_storage = False

        self.extraction_thread = None
        self.storage_thread = None

        self.storage_started = None
        self.storage_release = None

    @asynccontextmanager
    async def transaction(self):
        assert not self.active_transaction

        self.active_transaction = True
        self.transaction_count += 1

        number = self.transaction_count

        old_current = self.current
        old_intents = self.intents.copy()

        self.events.append(f"begin:{number}")

        try:
            yield self

            if self.fail_commit == number:
                raise RuntimeError("Commit failed.")

        except BaseException:
            self.current = old_current
            self.intents = old_intents

            self.events.append(f"rollback:{number}")
            raise

        else:
            self.events.append(f"commit:{number}")

        finally:
            self.active_transaction = False

    async def current_time(self):
        """Return the authoritative repository clock."""
        assert self.active_transaction

        return self.now

    async def lock_student(self, user_id):
        assert self.active_transaction

        self.events.append("lock_student")

        return self.allowed and user_id == self.student

    async def get_current(self, user_id):
        assert self.active_transaction
        assert user_id == self.student

        self.events.append("get_current")

        return self.current

    async def reserve_upload(self, intent):
        assert self.active_transaction
        assert intent.storage_key not in self.intents

        self.events.append("reserve_upload")

        self.intents[intent.storage_key] = intent

    async def lock_file_intent(self, storage_key):
        assert self.active_transaction

        self.events.append("lock_file_intent")

        return self.intents.get(storage_key)

    async def activate_upload(self, document, *, now):
        assert self.active_transaction

        self.events.append("activate_upload")

        intent = self.intents[document.storage_key]

        assert intent.can_activate(now)
        assert intent.owner_id == document.user_id
        assert document.storage_key in self.files

        if self.current is not None:
            retired = CvFileIntent(
                storage_key=self.current.storage_key,
                owner_id=self.current.user_id,
                purpose="retired_document",
                due_at=now,
            )

            self.intents[retired.storage_key] = retired

        self.current = document

        del self.intents[document.storage_key]

        if self.fail_activation:
            raise RuntimeError("Activation failed.")

    async def delete_current(self, user_id, *, now):
        assert self.active_transaction
        assert user_id == self.student

        self.events.append("delete_current")

        if self.current is None:
            return False

        retired = CvFileIntent(
            storage_key=self.current.storage_key,
            owner_id=self.current.user_id,
            purpose="retired_document",
            due_at=now,
        )

        self.intents[retired.storage_key] = retired
        self.current = None

        return True

    def extract(self, content):
        self.events.append("extract")

        self.extraction_thread = get_ident()

        assert not self.active_transaction
        assert content == PDF

        if self.fail_extraction:
            raise CvPdfError("invalid_pdf")

        if self.revoke_after_extraction:
            self.allowed = False

        return "Python and computer engineering"

    def store(self, key, content):
        self.events.append("store")

        self.storage_thread = get_ident()

        assert self.active_transaction
        assert key in self.intents

        self.files[key] = content

        if self.storage_started is not None:
            self.storage_started.set()

        if self.storage_release is not None and not self.storage_release.wait(timeout=5):
            raise RuntimeError("Storage test timed out.")

        if self.expire_during_storage:
            self.now += UPLOAD_WINDOW

        if self.fail_storage:
            raise OSError("Storage failed.")

    def read(self, key):
        return self.files[key]

    def delete(self, key):
        self.events.append("physical_delete")

        self.files.pop(key, None)


@pytest.fixture
def harness():
    return Harness()


@pytest.fixture
def policy():
    return CvConsentPolicy(
        revision="test-policy-v1",
        external_services=("Example LLM provider",),
    )


@pytest.fixture
def consent(policy):
    return CvConsentRequest(
        accepted=True,
        consent_version=policy.version,
    )


@pytest.fixture
def service(harness, policy):
    return CvDocumentService(
        transactions=harness.transaction,
        storage=harness,
        extractor=harness,
        consent_policy=policy,
        upload_window=UPLOAD_WINDOW,
        clock=lambda: harness.now,
    )


async def upload(service, harness, consent):
    return await service.upload(
        harness.student,
        content=PDF,
        consent=consent,
    )


async def test_upload_commits_reservation_before_file_write(
    service,
    harness,
    consent,
):
    document = await upload(service, harness, consent)

    assert document == harness.current
    assert document.user_id == harness.student
    assert document.size_bytes == len(PDF)

    assert harness.files == {
        document.storage_key: PDF,
    }

    assert harness.intents == {}

    assert harness.events == [
        "begin:1",
        "lock_student",
        "commit:1",
        "extract",
        "begin:2",
        "lock_student",
        "reserve_upload",
        "commit:2",
        "begin:3",
        "lock_student",
        "lock_file_intent",
        "store",
        "activate_upload",
        "commit:3",
    ]


async def test_declined_consent_prevents_processing(
    service,
    harness,
    policy,
):
    consent = CvConsentRequest(
        accepted=False,
        consent_version=policy.version,
    )

    with pytest.raises(CvConsentError) as error:
        await upload(service, harness, consent)

    assert error.value.code == "cv_consent_required"

    assert "extract" not in harness.events
    assert harness.files == {}
    assert harness.intents == {}


async def test_outdated_consent_prevents_processing(
    service,
    harness,
):
    consent = CvConsentRequest(
        accepted=True,
        consent_version="0" * 64,
    )

    with pytest.raises(CvConsentError) as error:
        await upload(service, harness, consent)

    assert error.value.code == "cv_consent_outdated"

    assert "extract" not in harness.events
    assert harness.files == {}
    assert harness.intents == {}


async def test_unconfigured_policy_fails_closed(
    harness,
    consent,
):
    service = CvDocumentService(
        transactions=harness.transaction,
        storage=harness,
        extractor=harness,
        consent_policy=None,
        upload_window=UPLOAD_WINDOW,
        clock=lambda: harness.now,
    )

    with pytest.raises(CvConsentError) as error:
        await upload(service, harness, consent)

    assert error.value.code == "cv_consent_not_configured"

    assert "extract" not in harness.events
    assert harness.files == {}


@pytest.mark.parametrize(
    "operation",
    [
        "get",
        "upload",
        "delete",
    ],
)
async def test_unauthorized_student_cannot_manage_cv(
    service,
    harness,
    consent,
    operation,
):
    harness.allowed = False

    with pytest.raises(ProfileAccessDenied):
        if operation == "get":
            await service.get(harness.student)

        elif operation == "upload":
            await upload(service, harness, consent)

        else:
            await service.delete(harness.student)

    assert "extract" not in harness.events
    assert "store" not in harness.events
    assert "delete_current" not in harness.events
    assert harness.intents == {}
    assert harness.files == {}


async def test_account_access_is_rechecked_after_extraction(
    service,
    harness,
    consent,
):
    harness.revoke_after_extraction = True

    with pytest.raises(ProfileAccessDenied):
        await upload(service, harness, consent)

    assert "extract" in harness.events
    assert "reserve_upload" not in harness.events
    assert "store" not in harness.events
    assert harness.files == {}


async def test_invalid_replacement_preserves_previous_cv(
    service,
    harness,
    consent,
):
    original = await upload(service, harness, consent)

    harness.fail_extraction = True

    with pytest.raises(CvPdfError):
        await upload(service, harness, consent)

    assert harness.current == original

    assert harness.files == {
        original.storage_key: PDF,
    }

    assert harness.intents == {}


async def test_failed_reservation_commit_prevents_file_write(
    service,
    harness,
    consent,
):
    harness.fail_commit = 2

    with pytest.raises(RuntimeError, match="Commit failed"):
        await upload(service, harness, consent)

    assert "store" not in harness.events
    assert harness.current is None
    assert harness.files == {}
    assert harness.intents == {}


async def test_successful_replacement_retires_previous_cv(
    service,
    harness,
    consent,
):
    original = await upload(service, harness, consent)

    replacement = await upload(service, harness, consent)

    assert harness.current == replacement

    assert replacement.id != original.id
    assert replacement.storage_key != original.storage_key

    assert replacement.storage_key not in harness.intents

    retired = harness.intents[original.storage_key]

    assert retired.purpose == "retired_document"
    assert retired.eligible_for_cleanup(harness.now)

    assert original.storage_key in harness.files
    assert "physical_delete" not in harness.events


@pytest.mark.parametrize(
    "failure",
    [
        "storage",
        "activation",
        "commit",
    ],
)
async def test_failed_replacement_preserves_old_cv_and_recovery_intent(
    service,
    harness,
    consent,
    failure,
):
    original = await upload(service, harness, consent)

    if failure == "storage":
        harness.fail_storage = True

        expected_error = OSError

    elif failure == "activation":
        harness.fail_activation = True

        expected_error = RuntimeError

    else:
        harness.fail_commit = harness.transaction_count + 3

        expected_error = RuntimeError

    with pytest.raises(expected_error):
        await upload(service, harness, consent)

    assert harness.current == original
    assert harness.files[original.storage_key] == PDF
    assert original.storage_key not in harness.intents

    assert len(harness.intents) == 1

    abandoned = next(iter(harness.intents.values()))

    assert abandoned.purpose == "staged_upload"

    assert abandoned.storage_key != original.storage_key

    assert abandoned.eligible_for_cleanup(
        abandoned.due_at,
    )


async def test_expired_upload_is_not_activated(
    service,
    harness,
    consent,
):
    original = await upload(service, harness, consent)

    harness.expire_during_storage = True

    with pytest.raises(CvUploadExpired):
        await upload(service, harness, consent)

    assert harness.current == original
    assert len(harness.intents) == 1

    abandoned = next(iter(harness.intents.values()))

    assert abandoned.eligible_for_cleanup(harness.now)
    assert abandoned.storage_key in harness.files


async def test_get_missing_cv_returns_none(
    service,
    harness,
):
    assert await service.get(harness.student) is None

    assert harness.files == {}
    assert harness.intents == {}


async def test_get_returns_current_cv(
    service,
    harness,
    consent,
):
    document = await upload(service, harness, consent)

    assert await service.get(harness.student) == document


async def test_delete_retires_current_document(
    service,
    harness,
    consent,
):
    document = await upload(service, harness, consent)

    assert await service.delete(harness.student)

    assert harness.current is None

    retired = harness.intents[document.storage_key]

    assert retired.purpose == "retired_document"
    assert retired.eligible_for_cleanup(harness.now)

    assert document.storage_key in harness.files


async def test_repeated_deletion_is_idempotent(
    service,
    harness,
    consent,
):
    document = await upload(service, harness, consent)

    assert await service.delete(harness.student)
    assert not await service.delete(harness.student)

    assert set(harness.intents) == {
        document.storage_key,
    }


async def test_failed_deletion_commit_preserves_document(
    service,
    harness,
    consent,
):
    document = await upload(service, harness, consent)

    harness.fail_commit = harness.transaction_count + 1

    with pytest.raises(RuntimeError, match="Commit failed"):
        await service.delete(harness.student)

    assert harness.current == document
    assert harness.intents == {}
    assert document.storage_key in harness.files


async def test_pdf_and_storage_operations_run_off_event_loop(
    service,
    harness,
    consent,
):
    event_loop_thread = get_ident()

    await upload(service, harness, consent)

    assert harness.extraction_thread is not None
    assert harness.storage_thread is not None

    assert harness.extraction_thread != event_loop_thread
    assert harness.storage_thread != event_loop_thread


async def test_cancelled_upload_keeps_lock_until_file_write_finishes(
    service,
    harness,
    consent,
):
    harness.storage_started = Event()
    harness.storage_release = Event()

    task = asyncio.create_task(
        upload(service, harness, consent),
    )

    try:
        started = await asyncio.to_thread(
            harness.storage_started.wait,
            5,
        )

        assert started
        assert harness.active_transaction

        task.cancel()

        await asyncio.sleep(0)

        assert not task.done()
        assert harness.active_transaction

    finally:
        harness.storage_release.set()

    with pytest.raises(asyncio.CancelledError):
        await task

    assert not harness.active_transaction
    assert harness.current is None

    assert len(harness.intents) == 1

    abandoned = next(iter(harness.intents.values()))

    assert abandoned.purpose == "staged_upload"
    assert abandoned.storage_key in harness.files


@pytest.mark.parametrize(
    "window",
    [
        timedelta(0),
        timedelta(seconds=-1),
    ],
)
def test_upload_window_must_be_positive(
    harness,
    policy,
    window,
):
    with pytest.raises(ValueError):
        CvDocumentService(
            transactions=harness.transaction,
            storage=harness,
            extractor=harness,
            consent_policy=policy,
            upload_window=window,
        )


async def test_default_clock_uses_repository_time(
    harness,
    policy,
    consent,
):
    """Production defaults must use the repository clock."""

    service = CvDocumentService(
        transactions=harness.transaction,
        storage=harness,
        extractor=harness,
        consent_policy=policy,
        upload_window=UPLOAD_WINDOW,
    )

    document = await upload(
        service,
        harness,
        consent,
    )

    assert document.consented_at == NOW
    assert document.uploaded_at == NOW

    assert harness.current == document
    assert harness.intents == {}

    # Deletion must also use the authoritative repository clock.
    harness.now += timedelta(minutes=10)

    assert await service.delete(harness.student)

    retired = harness.intents[document.storage_key]

    assert retired.purpose == "retired_document"
    assert retired.due_at == harness.now
