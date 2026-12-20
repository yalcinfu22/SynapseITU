"""Private CV upload HTTP contracts and multipart resource limits."""

from datetime import UTC, datetime
from unittest.mock import create_autospec
from uuid import uuid4

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.auth.current_user import CurrentUser, authenticate
from app.errors import ApiError
from app.main import create_app
from app.profiles import cv_upload
from app.profiles.cv_api import get_cv_service
from app.profiles.cv_consent import (
    CvConsentError,
    CvConsentPolicy,
    CvConsentReceipt,
    CvConsentRequest,
)
from app.profiles.cv_models import (
    CvDocumentOut,
    create_cv_document,
)
from app.profiles.cv_pdf import CvPdfError
from app.profiles.cv_service import (
    CvDocumentService,
    CvUploadExpired,
)
from app.profiles.cv_upload import read_cv_upload
from app.profiles.service import ProfileAccessDenied

CV_URL = "/profiles/me/cv"

NOW = datetime(
    2026,
    12,
    8,
    12,
    0,
    tzinfo=UTC,
)

PDF = b"%PDF-1.7 synthetic private CV"

BOUNDARY = b"synapseitu-test-boundary"

CONTENT_TYPE = "multipart/form-data; boundary=" + BOUNDARY.decode("ascii")


@pytest.fixture
def student():
    return CurrentUser(
        id=uuid4(),
        role="student",
        verified=True,
    )


@pytest.fixture
def policy():
    return CvConsentPolicy(
        revision="upload-test-v1",
        external_services=(),
    )


@pytest.fixture
def document(student, policy):
    return create_cv_document(
        user_id=student.id,
        size_bytes=len(PDF),
        consent=CvConsentReceipt(
            consent_version=policy.version,
            consented_at=NOW,
        ),
        now=NOW,
    )


@pytest.fixture
def service(document):
    mock = create_autospec(
        CvDocumentService,
        instance=True,
    )

    mock.upload.return_value = document

    return mock


@pytest.fixture
def app(student, service):
    application = create_app()

    async def authenticate_student():
        return student

    async def provide_service():
        return service

    application.dependency_overrides[authenticate] = authenticate_student

    application.dependency_overrides[get_cv_service] = provide_service

    return application


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


def upload_parts(
    policy,
    *,
    content=PDF,
    accepted="true",
):
    """Construct browser-compatible multipart fields."""

    return [
        (
            "file",
            (
                "private-student.pdf",
                content,
                "application/pdf",
            ),
        ),
        (
            "accepted",
            (None, accepted),
        ),
        (
            "consent_version",
            (None, policy.version),
        ),
    ]


def test_upload_returns_public_metadata(
    client,
    service,
    student,
    policy,
    document,
):
    response = client.post(
        CV_URL,
        files=upload_parts(policy),
    )

    assert response.status_code == 201

    assert response.json() == CvDocumentOut.of(
        document,
    ).model_dump(
        mode="json",
    )

    assert response.headers["cache-control"] == "no-store"

    assert str(document.storage_key) not in response.text
    assert str(student.id) not in response.text

    assert "private-student.pdf" not in response.text

    service.upload.assert_awaited_once_with(
        student.id,
        content=PDF,
        consent=CvConsentRequest(
            accepted=True,
            consent_version=policy.version,
        ),
    )


@pytest.mark.parametrize(
    ("account", "status", "code"),
    [
        ("anonymous", 401, "not_authenticated"),
        ("owner", 403, "forbidden"),
        ("admin", 403, "forbidden"),
        ("unverified", 403, "not_verified"),
        ("suspended", 403, "account_suspended"),
    ],
)
def test_upload_requires_verified_student_before_parsing(
    app,
    client,
    service,
    account,
    status,
    code,
):
    async def authenticate_account():
        if account == "anonymous":
            return None

        role = account if account in {"owner", "admin"} else "student"

        return CurrentUser(
            id=uuid4(),
            role=role,
            verified=account != "unverified",
            suspended=account == "suspended",
        )

    app.dependency_overrides[authenticate] = authenticate_account

    # Deliberately malformed body. Authentication must be
    # rejected before application-level multipart parsing.
    response = client.post(
        CV_URL,
        content=b"not a multipart upload",
        headers={
            "Content-Type": "text/plain",
        },
    )

    assert response.status_code == status

    assert response.json()["error"]["code"] == code

    service.upload.assert_not_awaited()


def test_unconfigured_upload_service_fails_closed(
    app,
    client,
    service,
):
    app.dependency_overrides.pop(
        get_cv_service,
    )

    response = client.post(
        CV_URL,
        content=b"not a multipart upload",
        headers={
            "Content-Type": "text/plain",
        },
    )

    assert response.status_code == 503

    assert response.json()["error"]["code"] == "not_configured"

    service.upload.assert_not_awaited()


@pytest.mark.parametrize(
    "invalid_input",
    [
        "missing_file",
        "missing_accepted",
        "missing_version",
        "duplicate_field",
        "unknown_field",
        "invalid_accepted",
        "invalid_version",
        "missing_filename",
        "empty_file",
        "multiple_files",
    ],
)
def test_invalid_multipart_never_invokes_service(
    client,
    service,
    policy,
    invalid_input,
):
    parts = upload_parts(policy)

    if invalid_input == "missing_file":
        del parts[0]

    elif invalid_input == "missing_accepted":
        del parts[1]

    elif invalid_input == "missing_version":
        del parts[2]

    elif invalid_input == "duplicate_field":
        parts.append(
            ("accepted", (None, "false")),
        )

    elif invalid_input == "unknown_field":
        parts.append(
            ("student_id", (None, str(uuid4()))),
        )

    elif invalid_input == "invalid_accepted":
        parts[1] = (
            "accepted",
            (None, "yes"),
        )

    elif invalid_input == "invalid_version":
        parts[2] = (
            "consent_version",
            (None, "not-a-policy-version"),
        )

    elif invalid_input == "missing_filename":
        parts[0] = (
            "file",
            (None, PDF),
        )

    elif invalid_input == "empty_file":
        parts[0] = (
            "file",
            (
                "empty.pdf",
                b"",
                "application/pdf",
            ),
        )

    elif invalid_input == "multiple_files":
        parts.append(
            (
                "file",
                (
                    "second.pdf",
                    PDF,
                    "application/pdf",
                ),
            ),
        )

    response = client.post(
        CV_URL,
        files=parts,
    )

    assert response.status_code == 422

    assert response.json()["error"]["code"] == "invalid_cv_upload"

    service.upload.assert_not_awaited()


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [
        (
            CvConsentError("cv_consent_required"),
            422,
            "cv_consent_required",
        ),
        (
            CvConsentError("cv_consent_outdated"),
            422,
            "cv_consent_outdated",
        ),
        (
            CvConsentError("cv_consent_not_configured"),
            503,
            "cv_consent_not_configured",
        ),
        (
            CvPdfError("pdf_too_large"),
            413,
            "pdf_too_large",
        ),
        (
            CvPdfError("invalid_pdf"),
            422,
            "invalid_pdf",
        ),
        (
            CvPdfError("encrypted_pdf"),
            422,
            "encrypted_pdf",
        ),
        (
            CvPdfError("pdf_no_text"),
            422,
            "pdf_no_text",
        ),
        (
            CvPdfError("pdf_too_many_pages"),
            422,
            "pdf_too_many_pages",
        ),
        (
            CvPdfError("pdf_text_too_large"),
            422,
            "pdf_text_too_large",
        ),
        (
            CvPdfError("pdf_processing_timeout"),
            503,
            "pdf_processing_timeout",
        ),
        (
            CvPdfError("pdf_processing_failed"),
            503,
            "pdf_processing_failed",
        ),
        (
            CvUploadExpired("private-internal-detail"),
            409,
            "cv_upload_expired",
        ),
        (
            ProfileAccessDenied("private-internal-detail"),
            403,
            "forbidden",
        ),
        (
            OSError("private-internal-detail"),
            503,
            "cv_unavailable",
        ),
        (
            SQLAlchemyError("private-internal-detail"),
            503,
            "cv_unavailable",
        ),
    ],
)
def test_upload_service_errors_are_sanitized(
    client,
    service,
    student,
    policy,
    failure,
    status,
    code,
):
    service.upload.side_effect = failure

    accepted = code != "cv_consent_required"

    response = client.post(
        CV_URL,
        files=upload_parts(
            policy,
            accepted="true" if accepted else "false",
        ),
    )

    assert response.status_code == status

    assert response.json()["error"]["code"] == code

    assert "private-internal-detail" not in response.text
    assert "private-student.pdf" not in response.text

    service.upload.assert_awaited_once_with(
        student.id,
        content=PDF,
        consent=CvConsentRequest(
            accepted=accepted,
            consent_version=policy.version,
        ),
    )


def test_oversized_file_is_rejected_before_service(
    client,
    service,
    policy,
    monkeypatch,
):
    # Reduce the limit for this test instead of allocating
    # an unnecessarily large test document.
    monkeypatch.setattr(
        cv_upload,
        "MAX_CV_BYTES",
        len(PDF) - 1,
    )

    response = client.post(
        CV_URL,
        files=upload_parts(policy),
    )

    assert response.status_code == 413

    assert response.json()["error"]["code"] == "pdf_too_large"

    service.upload.assert_not_awaited()


def test_openapi_declares_multipart_upload_contract(
    client,
):
    response = client.get("/openapi.json")

    assert response.status_code == 200

    operation = response.json()["paths"][CV_URL]["post"]

    assert set(operation["responses"]) == {
        "201",
        "401",
        "403",
        "409",
        "413",
        "422",
        "503",
    }

    body = operation["requestBody"]

    assert body["required"] is True

    schema = body["content"]["multipart/form-data"]["schema"]

    assert set(schema["required"]) == {
        "file",
        "accepted",
        "consent_version",
    }

    assert schema["additionalProperties"] is False

    assert schema["properties"]["file"]["format"] == "binary"

    assert schema["properties"]["accepted"]["enum"] == [
        "true",
        "false",
    ]


def multipart_body(
    policy,
    *,
    content=PDF,
):
    """Construct a deterministic multipart body for streaming tests."""

    version = policy.version.encode("ascii")

    return b"".join(
        [
            b"--" + BOUNDARY + b"\r\n",
            b'Content-Disposition: form-data; name="file"; filename="synthetic.pdf"\r\n',
            b"Content-Type: application/pdf\r\n\r\n",
            content,
            b"\r\n",
            b"--" + BOUNDARY + b"\r\n",
            b'Content-Disposition: form-data; name="accepted"\r\n\r\n',
            b"true\r\n",
            b"--" + BOUNDARY + b"\r\n",
            b'Content-Disposition: form-data; name="consent_version"\r\n\r\n',
            version,
            b"\r\n",
            b"--" + BOUNDARY + b"--\r\n",
        ],
    )


def make_request(
    chunks,
    *,
    content_type=CONTENT_TYPE,
    declared_size=None,
):
    """Build an ASGI request with controlled receive-event boundaries."""

    received = []

    headers = [
        (
            b"content-type",
            content_type.encode("ascii"),
        ),
    ]

    if declared_size is not None:
        headers.append(
            (
                b"content-length",
                str(declared_size).encode("ascii"),
            ),
        )

    async def receive():
        index = len(received)

        if index >= len(chunks):
            return {
                "type": "http.disconnect",
            }

        chunk = chunks[index]

        received.append(chunk)

        return {
            "type": "http.request",
            "body": chunk,
            "more_body": index < len(chunks) - 1,
        }

    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": CV_URL,
            "headers": headers,
        },
        receive=receive,
    )

    return request, received


async def test_fragmented_multipart_without_content_length(
    policy,
):
    body = multipart_body(policy)

    # Split boundaries, part headers and file contents across
    # separate ASGI receive events.
    chunks = [body[index : index + 3] for index in range(0, len(body), 3)]

    request, received = make_request(chunks)

    upload = await read_cv_upload(request)

    assert upload.content == PDF

    assert upload.consent == CvConsentRequest(
        accepted=True,
        consent_version=policy.version,
    )

    assert b"".join(received) == body


async def test_actual_request_size_limit_without_content_length(
    policy,
    monkeypatch,
):
    body = multipart_body(policy)

    monkeypatch.setattr(
        cv_upload,
        "MAX_CV_REQUEST_BYTES",
        len(body) - 1,
    )

    request, received = make_request(
        [
            body[:-1],
            body[-1:],
        ],
    )

    with pytest.raises(ApiError) as error:
        await read_cv_upload(request)

    assert error.value.status == 413

    assert error.value.code == "cv_request_too_large"

    assert len(received) == 2


async def test_oversized_content_length_is_rejected_before_reading():
    request, received = make_request(
        [b"unread private request"],
        declared_size=cv_upload.MAX_CV_REQUEST_BYTES + 1,
    )

    with pytest.raises(ApiError) as error:
        await read_cv_upload(request)

    assert error.value.status == 413

    assert error.value.code == "cv_request_too_large"

    assert received == []


async def test_mismatched_declared_content_length_is_rejected(
    policy,
):
    body = multipart_body(policy)

    request, _ = make_request(
        [body],
        declared_size=len(body) - 1,
    )

    with pytest.raises(ApiError) as error:
        await read_cv_upload(request)

    assert error.value.status == 422

    assert error.value.code == "invalid_cv_upload"


async def test_incomplete_multipart_is_rejected(
    policy,
):
    body = multipart_body(policy)

    closing_boundary = b"--" + BOUNDARY + b"--\r\n"

    assert body.endswith(closing_boundary)

    truncated = body[: -len(closing_boundary)]

    request, _ = make_request(
        [truncated],
    )

    with pytest.raises(ApiError) as error:
        await read_cv_upload(request)

    assert error.value.status == 422

    assert error.value.code == "invalid_cv_upload"


@pytest.mark.parametrize(
    "extra_byte",
    [
        False,
        True,
    ],
)
async def test_pdf_size_boundary(
    policy,
    monkeypatch,
    extra_byte,
):
    limit = 32

    monkeypatch.setattr(
        cv_upload,
        "MAX_CV_BYTES",
        limit,
    )

    content = b"x" * (limit + int(extra_byte))

    body = multipart_body(
        policy,
        content=content,
    )

    request, _ = make_request([body])

    if extra_byte:
        with pytest.raises(ApiError) as error:
            await read_cv_upload(request)

        assert error.value.status == 413

        assert error.value.code == "pdf_too_large"

    else:
        upload = await read_cv_upload(request)

        assert upload.content == content

        assert len(upload.content) == limit


@pytest.mark.parametrize(
    "content_type",
    [
        "application/json",
        "multipart/form-data",
    ],
)
async def test_invalid_content_type_is_rejected_before_reading(
    content_type,
):
    request, received = make_request(
        [b"unread private request"],
        content_type=content_type,
    )

    with pytest.raises(ApiError) as error:
        await read_cv_upload(request)

    assert error.value.status == 422

    assert error.value.code == "invalid_cv_upload"

    assert received == []
