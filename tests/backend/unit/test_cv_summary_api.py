"""Authenticated CV summary HTTP contracts and privacy boundaries."""

from unittest.mock import create_autospec
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.auth.current_user import CurrentUser, authenticate
from app.cv_summary.models import CvSummary, CvSummaryResult
from app.main import create_app
from app.profiles.cv_consent import CvConsentError
from app.profiles.cv_summary_api import get_cv_summary_reader
from app.profiles.cv_summary_reader import CvSummaryReader
from app.profiles.service import ProfileAccessDenied

SUMMARY_URL = "/profiles/me/cv/summary"

READY = CvSummaryResult(
    status="ready",
    summary=CvSummary(
        skills=["Python", "PostgreSQL"],
        interests=["Machine learning"],
    ),
)

PENDING = CvSummaryResult(
    status="pending",
)


@pytest.fixture
def student():
    return CurrentUser(
        id=uuid4(),
        role="student",
        verified=True,
    )


@pytest.fixture
def reader():
    mock = create_autospec(
        CvSummaryReader,
        instance=True,
    )

    mock.get.return_value = READY

    return mock


@pytest.fixture
def app(student, reader):
    application = create_app()

    async def authenticate_student():
        return student

    async def provide_reader():
        return reader

    application.dependency_overrides[authenticate] = authenticate_student

    application.dependency_overrides[get_cv_summary_reader] = provide_reader

    return application


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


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
def test_summary_requires_verified_student(
    app,
    client,
    reader,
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

    response = client.get(SUMMARY_URL)

    assert response.status_code == status

    assert response.json()["error"]["code"] == code

    reader.get.assert_not_awaited()


def test_unconfigured_summary_reader_fails_closed(
    app,
    client,
    reader,
):
    app.dependency_overrides.pop(
        get_cv_summary_reader,
    )

    response = client.get(SUMMARY_URL)

    assert response.status_code == 503

    assert response.json()["error"]["code"] == "not_configured"

    reader.get.assert_not_awaited()


def test_ready_summary_returns_only_public_schema(
    client,
    reader,
    student,
):
    response = client.get(SUMMARY_URL)

    assert response.status_code == 200

    assert response.json() == READY.model_dump(
        mode="json",
    )

    assert response.headers["cache-control"] == "no-store"

    assert set(response.json()) == {
        "status",
        "summary",
    }

    assert set(response.json()["summary"]) == {
        "skills",
        "interests",
        "highlights",
        "inferred_interests",
    }

    assert str(student.id) not in response.text

    reader.get.assert_awaited_once_with(student.id)


def test_ready_summary_returns_the_paragraph_and_the_inferred_interests(
    client,
    reader,
):
    reader.get.return_value = CvSummaryResult(
        status="ready",
        summary=CvSummary(
            skills=["Python"],
            interests=[],
            highlights="Built a line follower robot with Python.",
            inferred_interests=["Robotics"],
        ),
    )

    assert client.get(SUMMARY_URL).json()["summary"] == {
        "skills": ["Python"],
        "interests": [],
        "highlights": "Built a line follower robot with Python.",
        "inferred_interests": ["Robotics"],
    }


def test_pending_summary_returns_200(
    client,
    reader,
    student,
):
    reader.get.return_value = PENDING

    response = client.get(SUMMARY_URL)

    assert response.status_code == 200

    assert response.json() == {
        "status": "pending",
        "summary": None,
    }

    assert response.headers["cache-control"] == "no-store"

    reader.get.assert_awaited_once_with(student.id)


@pytest.mark.parametrize("status", ["unsupported", "exhausted"])
def test_terminal_summary_returns_safe_status(client, reader, status):
    reader.get.return_value = CvSummaryResult(status=status)

    response = client.get(SUMMARY_URL)

    assert response.status_code == 200
    assert response.json() == {"status": status, "summary": None}
    assert response.headers["cache-control"] == "no-store"


def test_empty_ready_summary_is_valid(
    client,
    reader,
):
    reader.get.return_value = CvSummaryResult(
        status="ready",
        summary=CvSummary(
            skills=[],
            interests=[],
        ),
    )

    response = client.get(SUMMARY_URL)

    assert response.status_code == 200

    assert response.json() == {
        "status": "ready",
        "summary": {
            "skills": [],
            "interests": [],
            "highlights": None,
            "inferred_interests": [],
        },
    }


def test_missing_cv_returns_404(
    client,
    reader,
    student,
):
    reader.get.return_value = None

    response = client.get(SUMMARY_URL)

    assert response.status_code == 404

    assert response.json()["error"]["code"] == "cv_not_found"

    reader.get.assert_awaited_once_with(student.id)


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [
        (
            ProfileAccessDenied(
                "synthetic-private-account-detail",
            ),
            403,
            "forbidden",
        ),
        (
            SQLAlchemyError(
                "synthetic-private-database-detail",
            ),
            503,
            "cv_unavailable",
        ),
        (
            OSError(
                "synthetic-private-storage-detail",
            ),
            503,
            "cv_unavailable",
        ),
        (
            CvConsentError(
                "cv_consent_not_configured",
            ),
            503,
            "cv_consent_not_configured",
        ),
    ],
)
def test_summary_errors_are_sanitized(
    client,
    reader,
    failure,
    status,
    code,
):
    reader.get.side_effect = failure

    response = client.get(SUMMARY_URL)

    assert response.status_code == status

    assert response.json()["error"]["code"] == code

    assert "synthetic-private" not in response.text


def test_openapi_declares_summary_contract(client):
    response = client.get("/openapi.json")

    assert response.status_code == 200

    operation = response.json()["paths"][SUMMARY_URL]["get"]

    assert set(operation["responses"]) == {
        "200",
        "401",
        "403",
        "404",
        "503",
    }
