"""Authenticated private CV API and consent disclosure tests."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import create_autospec
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app
from app.profiles.cv_api import get_cv_service
from app.profiles.cv_consent import (
    CvConsentError,
    CvConsentPolicy,
    CvConsentReceipt,
)
from app.profiles.cv_models import CvDocumentOut, create_cv_document
from app.profiles.cv_pdf import PdfTextExtractor
from app.profiles.cv_repository import CvRepository
from app.profiles.cv_service import CvDocumentService
from app.profiles.cv_storage import PrivateCvStorage
from app.profiles.service import ProfileAccessDenied

CV_URL = "/profiles/me/cv"
CONSENT_URL = f"{CV_URL}/consent"

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)

OPERATIONS = [
    ("GET", CONSENT_URL, "get_consent_disclosure"),
    ("GET", CV_URL, "get"),
    ("DELETE", CV_URL, "delete"),
]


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
        revision="api-test-v1",
        external_services=("Example LLM provider",),
    )


@pytest.fixture
def document(student, policy):
    return create_cv_document(
        user_id=student.id,
        size_bytes=1024,
        consent=CvConsentReceipt(
            consent_version=policy.version,
            consented_at=NOW,
        ),
        now=NOW,
    )


@pytest.fixture
def service(policy, document):
    mock = create_autospec(
        CvDocumentService,
        instance=True,
    )

    mock.get_consent_disclosure.return_value = policy.disclosure()
    mock.get.return_value = document
    mock.delete.return_value = True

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


@pytest.mark.parametrize(
    ("method", "path", "operation"),
    OPERATIONS,
)
@pytest.mark.parametrize(
    ("account", "expected_status", "expected_code"),
    [
        ("anonymous", 401, "not_authenticated"),
        ("owner", 403, "forbidden"),
        ("admin", 403, "forbidden"),
        ("unverified", 403, "not_verified"),
        ("suspended", 403, "account_suspended"),
    ],
)
def test_cv_endpoints_require_verified_student(
    app,
    client,
    service,
    method,
    path,
    operation,
    account,
    expected_status,
    expected_code,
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

    response = client.request(method, path)

    assert response.status_code == expected_status

    assert response.json()["error"]["code"] == expected_code

    getattr(service, operation).assert_not_awaited()

    service.upload.assert_not_awaited()


@pytest.mark.parametrize(
    ("method", "path", "operation"),
    OPERATIONS,
)
def test_unconfigured_service_fails_closed(
    app,
    client,
    service,
    method,
    path,
    operation,
):
    app.dependency_overrides.pop(get_cv_service)

    response = client.request(method, path)

    assert response.status_code == 503

    assert response.json()["error"]["code"] == "not_configured"

    getattr(service, operation).assert_not_awaited()


@pytest.mark.parametrize(
    ("method", "path", "operation"),
    OPERATIONS,
)
def test_authoritative_account_rejection_returns_403(
    client,
    service,
    method,
    path,
    operation,
):
    getattr(service, operation).side_effect = ProfileAccessDenied(
        "Internal private account-state detail.",
    )

    response = client.request(method, path)

    assert response.status_code == 403

    assert response.json()["error"]["code"] == "forbidden"

    assert "Internal private account-state detail." not in response.text


@pytest.mark.parametrize(
    ("method", "path", "operation"),
    OPERATIONS,
)
@pytest.mark.parametrize(
    "error_type",
    [
        OSError,
        SQLAlchemyError,
    ],
)
def test_infrastructure_errors_are_sanitized(
    client,
    service,
    method,
    path,
    operation,
    error_type,
):
    private_detail = "synthetic-private-storage-or-database-detail"

    getattr(service, operation).side_effect = error_type(
        private_detail,
    )

    response = client.request(method, path)

    assert response.status_code == 503

    assert response.json()["error"]["code"] == "cv_unavailable"

    assert private_detail not in response.text


def test_consent_disclosure_returns_current_policy(
    client,
    service,
    student,
    policy,
):
    response = client.get(CONSENT_URL)

    assert response.status_code == 200

    assert response.json() == {
        "consent_version": policy.version,
        "external_services": ["Example LLM provider"],
    }

    assert response.headers["cache-control"] == "no-store"

    service.get_consent_disclosure.assert_awaited_once_with(
        student.id,
    )

    service.upload.assert_not_awaited()


def test_explicit_local_only_policy_is_supported(
    client,
    service,
):
    policy = CvConsentPolicy(
        revision="local-only-v1",
        external_services=(),
    )

    service.get_consent_disclosure.return_value = policy.disclosure()

    response = client.get(CONSENT_URL)

    assert response.status_code == 200

    assert response.json() == {
        "consent_version": policy.version,
        "external_services": [],
    }


def test_missing_consent_policy_fails_closed(
    client,
    service,
):
    service.get_consent_disclosure.side_effect = CvConsentError(
        "cv_consent_not_configured",
    )

    response = client.get(CONSENT_URL)

    assert response.status_code == 503

    assert response.json()["error"]["code"] == "cv_consent_not_configured"


def test_get_returns_only_public_document_metadata(
    client,
    service,
    student,
    document,
):
    response = client.get(CV_URL)

    assert response.status_code == 200

    assert response.json() == CvDocumentOut.of(document).model_dump(
        mode="json",
    )

    assert set(response.json()) == {
        "id",
        "size_bytes",
        "consent_version",
        "consented_at",
        "uploaded_at",
    }

    assert str(document.storage_key) not in response.text

    assert str(document.user_id) not in response.text

    assert response.headers["cache-control"] == "no-store"

    service.get.assert_awaited_once_with(student.id)


def test_missing_document_returns_404(
    client,
    service,
    student,
):
    service.get.return_value = None

    response = client.get(CV_URL)

    assert response.status_code == 404

    assert response.json()["error"]["code"] == "cv_not_found"

    service.get.assert_awaited_once_with(student.id)


@pytest.mark.parametrize(
    "document_exists",
    [
        True,
        False,
    ],
)
def test_delete_is_idempotent_and_has_empty_response(
    client,
    service,
    student,
    document_exists,
):
    service.delete.return_value = document_exists

    response = client.delete(CV_URL)

    assert response.status_code == 204

    assert response.content == b""

    assert response.headers["cache-control"] == "no-store"

    service.delete.assert_awaited_once_with(student.id)


def test_arbitrary_student_cv_endpoint_does_not_exist(
    client,
    service,
):
    response = client.get(
        f"/profiles/{uuid4()}/cv",
    )

    assert response.status_code == 404

    service.get.assert_not_awaited()


def test_openapi_declares_private_cv_endpoints(
    client,
):
    response = client.get("/openapi.json")

    assert response.status_code == 200

    paths = response.json()["paths"]

    consent_responses = paths[CONSENT_URL]["get"]["responses"]

    assert set(consent_responses) == {
        "200",
        "401",
        "403",
        "503",
    }

    metadata_responses = paths[CV_URL]["get"]["responses"]

    assert set(metadata_responses) == {
        "200",
        "401",
        "403",
        "404",
        "503",
    }

    delete_responses = paths[CV_URL]["delete"]["responses"]

    assert set(delete_responses) == {
        "204",
        "401",
        "403",
        "503",
    }

    assert "content" not in delete_responses["204"]


def make_disclosure_service(
    *,
    policy,
    allowed=True,
):
    repository = create_autospec(
        CvRepository,
        instance=True,
    )

    repository.lock_student.return_value = allowed

    @asynccontextmanager
    async def transaction():
        yield repository

    storage = create_autospec(
        PrivateCvStorage,
        instance=True,
    )

    extractor = create_autospec(
        PdfTextExtractor,
        instance=True,
    )

    service = CvDocumentService(
        transactions=transaction,
        storage=storage,
        extractor=extractor,
        consent_policy=policy,
        upload_window=timedelta(minutes=5),
    )

    return service, repository, storage, extractor


async def test_service_discloses_authoritative_consent_policy(
    student,
    policy,
):
    service, repository, storage, extractor = make_disclosure_service(
        policy=policy,
    )

    disclosure = await service.get_consent_disclosure(
        student.id,
    )

    assert disclosure == policy.disclosure()

    repository.lock_student.assert_awaited_once_with(
        student.id,
    )

    repository.reserve_upload.assert_not_awaited()

    repository.get_current.assert_not_awaited()

    storage.store.assert_not_called()

    extractor.extract.assert_not_called()


async def test_service_rechecks_student_before_disclosure(
    student,
    policy,
):
    service, repository, storage, extractor = make_disclosure_service(
        policy=policy,
        allowed=False,
    )

    with pytest.raises(ProfileAccessDenied):
        await service.get_consent_disclosure(student.id)

    repository.lock_student.assert_awaited_once_with(
        student.id,
    )

    storage.store.assert_not_called()

    extractor.extract.assert_not_called()


async def test_service_requires_configured_consent_policy(
    student,
):
    service, repository, storage, extractor = make_disclosure_service(
        policy=None,
    )

    with pytest.raises(CvConsentError) as error:
        await service.get_consent_disclosure(student.id)

    assert error.value.code == "cv_consent_not_configured"

    repository.lock_student.assert_awaited_once_with(
        student.id,
    )

    storage.store.assert_not_called()

    extractor.extract.assert_not_called()
