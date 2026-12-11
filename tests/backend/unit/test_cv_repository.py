"""Private CV persistence and recoverable file-operation invariants."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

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

UPLOAD_WINDOW = timedelta(minutes=5)
RETRY_DELAY = timedelta(minutes=1)


@pytest.fixture
def staged_upload():
    return CvFileIntent(
        storage_key=uuid4(),
        owner_id=uuid4(),
        purpose="staged_upload",
        due_at=NOW + UPLOAD_WINDOW,
    )


@pytest.fixture
def retired_document():
    return CvFileIntent(
        storage_key=uuid4(),
        owner_id=uuid4(),
        purpose="retired_document",
        due_at=NOW,
    )


def test_staged_upload_can_be_activated_before_deadline(
    staged_upload,
):
    assert staged_upload.can_activate(NOW)
    assert not staged_upload.eligible_for_cleanup(NOW)


def test_expired_upload_becomes_eligible_for_cleanup(
    staged_upload,
):
    deadline = NOW + UPLOAD_WINDOW

    assert not staged_upload.can_activate(deadline)
    assert staged_upload.eligible_for_cleanup(deadline)


def test_retired_document_cannot_be_activated(
    retired_document,
):
    assert not retired_document.can_activate(NOW)
    assert retired_document.eligible_for_cleanup(NOW)


def test_cleanup_failure_schedules_another_attempt(
    retired_document,
):
    updated = retired_document.after_failure(
        now=NOW,
        retry_delay=RETRY_DELAY,
    )

    assert updated.storage_key == retired_document.storage_key
    assert updated.owner_id == retired_document.owner_id
    assert updated.purpose == retired_document.purpose
    assert updated.failed_attempts == 1
    assert updated.due_at == NOW + RETRY_DELAY

    assert retired_document.failed_attempts == 0

    assert not updated.eligible_for_cleanup(NOW)
    assert updated.eligible_for_cleanup(
        NOW + RETRY_DELAY,
    )


def test_failed_upload_cleanup_cannot_reactivate_document(
    staged_upload,
):
    deadline = NOW + UPLOAD_WINDOW

    updated = staged_upload.after_failure(
        now=deadline,
        retry_delay=RETRY_DELAY,
    )

    assert not updated.can_activate(deadline)

    assert not updated.can_activate(
        deadline + RETRY_DELAY,
    )


def test_cleanup_allows_initial_attempt_and_three_retries(
    retired_document,
):
    current = retired_document

    assert MAX_CLEANUP_ATTEMPTS == 4

    for attempt in range(MAX_CLEANUP_ATTEMPTS):
        assert current.failed_attempts == attempt

        assert current.eligible_for_cleanup(
            current.due_at,
        )

        current = current.after_failure(
            now=current.due_at,
            retry_delay=RETRY_DELAY,
        )

    assert current.failed_attempts == 4
    assert current.exhausted

    assert not current.eligible_for_cleanup(
        current.due_at + timedelta(days=1),
    )

    with pytest.raises(ValueError):
        current.after_failure(
            now=current.due_at,
            retry_delay=RETRY_DELAY,
        )


def test_cleanup_failure_cannot_be_recorded_before_due_time(
    staged_upload,
):
    with pytest.raises(ValueError):
        staged_upload.after_failure(
            now=NOW,
            retry_delay=RETRY_DELAY,
        )


@pytest.mark.parametrize(
    "delay",
    [
        timedelta(0),
        timedelta(seconds=-1),
    ],
)
def test_cleanup_retry_requires_positive_delay(
    retired_document,
    delay,
):
    with pytest.raises(ValueError):
        retired_document.after_failure(
            now=NOW,
            retry_delay=delay,
        )


@pytest.mark.parametrize(
    "attempts",
    [
        -1,
        MAX_CLEANUP_ATTEMPTS + 1,
        True,
        "1",
    ],
)
def test_rejects_invalid_failure_counts(attempts):
    with pytest.raises(ValidationError):
        CvFileIntent(
            storage_key=uuid4(),
            owner_id=uuid4(),
            purpose="retired_document",
            due_at=NOW,
            failed_attempts=attempts,
        )


def test_cleanup_deadline_requires_timezone():
    with pytest.raises(ValidationError):
        CvFileIntent(
            storage_key=uuid4(),
            owner_id=uuid4(),
            purpose="staged_upload",
            due_at=NOW.replace(tzinfo=None),
        )


def test_file_intent_normalizes_timestamp_to_utc():
    offset_time = NOW.astimezone(
        UTC,
    )

    intent = CvFileIntent(
        storage_key=uuid4(),
        owner_id=uuid4(),
        purpose="retired_document",
        due_at=offset_time,
    )

    assert intent.due_at == NOW
    assert intent.due_at.tzinfo == UTC


def test_file_intent_requires_aware_operation_time(
    staged_upload,
):
    with pytest.raises(ValueError):
        staged_upload.can_activate(
            NOW.replace(tzinfo=None),
        )

    with pytest.raises(ValueError):
        staged_upload.eligible_for_cleanup(
            NOW.replace(tzinfo=None),
        )


def test_file_intent_is_immutable(staged_upload):
    with pytest.raises(ValidationError):
        staged_upload.failed_attempts = 1


def test_file_intent_contains_only_recovery_metadata(
    staged_upload,
):
    assert set(staged_upload.model_dump()) == {
        "storage_key",
        "owner_id",
        "purpose",
        "due_at",
        "failed_attempts",
    }


def test_file_intent_serialization_round_trip(
    staged_upload,
):
    restored = CvFileIntent.model_validate_json(
        staged_upload.model_dump_json(),
    )

    assert restored == staged_upload


def test_recovery_intent_requires_owner_identity():
    with pytest.raises(ValidationError) as exc:
        CvFileIntent(storage_key=uuid4(), purpose="staged_upload", due_at=NOW)
    assert any(error["loc"] == ("owner_id",) for error in exc.value.errors())
