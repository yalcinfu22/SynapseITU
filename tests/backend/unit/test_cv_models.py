"""Private CV document metadata and identity invariants."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.profiles.cv_consent import CvConsentReceipt
from app.profiles.cv_models import (
    CvDocument,
    CvDocumentOut,
    create_cv_document,
)
from app.profiles.cv_pdf import MAX_CV_BYTES

CONSENT_TIME = datetime(
    2026,
    12,
    8,
    12,
    0,
    tzinfo=UTC,
)

UPLOAD_TIME = CONSENT_TIME + timedelta(seconds=5)

CONSENT_VERSION = "a" * 64


@pytest.fixture
def student():
    return uuid4()


@pytest.fixture
def receipt():
    return CvConsentReceipt(
        consent_version=CONSENT_VERSION,
        consented_at=CONSENT_TIME,
    )


@pytest.fixture
def document(student, receipt):
    return create_cv_document(
        user_id=student,
        size_bytes=1024,
        consent=receipt,
        now=UPLOAD_TIME,
    )


def test_creates_document_with_server_generated_identity(
    document,
    student,
):
    assert isinstance(document.id, UUID)
    assert isinstance(document.storage_key, UUID)
    assert document.id != document.storage_key

    assert document.user_id == student
    assert document.size_bytes == 1024


def test_preserves_consent_metadata(document):
    assert document.consent_version == CONSENT_VERSION
    assert document.consented_at == CONSENT_TIME
    assert document.uploaded_at == UPLOAD_TIME


def test_replacement_has_distinct_document_and_storage_keys(
    document,
    student,
    receipt,
):
    replacement = create_cv_document(
        user_id=student,
        size_bytes=2048,
        consent=receipt,
        now=UPLOAD_TIME + timedelta(seconds=1),
    )

    assert replacement.id != document.id
    assert replacement.storage_key != document.storage_key

    assert replacement.user_id == document.user_id


@pytest.mark.parametrize(
    "size",
    [
        1,
        1024,
        MAX_CV_BYTES,
    ],
)
def test_accepts_valid_document_size(
    student,
    receipt,
    size,
):
    document = create_cv_document(
        user_id=student,
        size_bytes=size,
        consent=receipt,
        now=UPLOAD_TIME,
    )

    assert document.size_bytes == size


@pytest.mark.parametrize(
    "size",
    [
        0,
        -1,
        MAX_CV_BYTES + 1,
        True,
        1024.5,
        "1024",
    ],
)
def test_rejects_invalid_document_size(
    student,
    receipt,
    size,
):
    with pytest.raises(ValidationError):
        create_cv_document(
            user_id=student,
            size_bytes=size,
            consent=receipt,
            now=UPLOAD_TIME,
        )


def test_upload_must_not_predate_consent(
    student,
    receipt,
):
    with pytest.raises(ValidationError):
        create_cv_document(
            user_id=student,
            size_bytes=1024,
            consent=receipt,
            now=CONSENT_TIME - timedelta(seconds=1),
        )


def test_upload_may_share_consent_timestamp(
    student,
    receipt,
):
    document = create_cv_document(
        user_id=student,
        size_bytes=1024,
        consent=receipt,
        now=CONSENT_TIME,
    )

    assert document.uploaded_at == document.consented_at


def test_upload_timestamp_requires_timezone(
    student,
    receipt,
):
    with pytest.raises(ValidationError):
        create_cv_document(
            user_id=student,
            size_bytes=1024,
            consent=receipt,
            now=UPLOAD_TIME.replace(tzinfo=None),
        )


def test_document_metadata_is_immutable(document):
    with pytest.raises(ValidationError):
        document.size_bytes = 2048


def test_document_does_not_allow_additional_metadata(document):
    data = document.model_dump()

    data["original_filename"] = "student-private-cv.pdf"

    with pytest.raises(ValidationError):
        CvDocument.model_validate(data)


def test_document_serialization_round_trip(document):
    restored = CvDocument.model_validate_json(document.model_dump_json())

    assert restored == document


def test_public_metadata_uses_explicit_allow_list(document):
    result = CvDocumentOut.of(document)

    assert result.model_dump(mode="json") == {
        "id": str(document.id),
        "size_bytes": 1024,
        "consent_version": CONSENT_VERSION,
        "consented_at": "2026-12-08T12:00:00Z",
        "uploaded_at": "2026-12-08T12:00:05Z",
    }


def test_public_metadata_does_not_expose_storage_key(
    document,
):
    result = CvDocumentOut.of(document)

    assert "storage_key" not in type(result).model_fields
    assert str(document.storage_key) not in result.model_dump_json()


def test_public_metadata_does_not_expose_student_identity(
    document,
):
    result = CvDocumentOut.of(document)

    assert "user_id" not in type(result).model_fields
    assert str(document.user_id) not in result.model_dump_json()


def test_public_metadata_contains_no_pdf_content(document):
    result = CvDocumentOut.of(document)

    assert "content" not in type(result).model_fields
    assert "text" not in type(result).model_fields
    assert "summary" not in type(result).model_fields
    assert "original_filename" not in type(result).model_fields


def test_internal_document_requires_distinct_storage_identity(
    document,
):
    data = document.model_dump()

    data["storage_key"] = document.id

    with pytest.raises(ValidationError):
        CvDocument.model_validate(data)
