"""Authenticated student profile HTTP API (FR-17, FR-18, NFR-03)."""

from unittest.mock import create_autospec
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app
from app.profiles.api import get_profile_service
from app.profiles.models import ProfileData
from app.profiles.service import (
    ProfileAccessDenied,
    ProfileResult,
    ProfileService,
)
from app.profiles.updates import ProfileUpdate, profile_completeness

PROFILE_URL = "/profiles/me"


def result_for(profile: ProfileData) -> ProfileResult:
    return ProfileResult(
        profile=profile,
        completeness=profile_completeness(profile),
    )


@pytest.fixture
def student():
    return CurrentUser(
        id=uuid4(),
        role="student",
        verified=True,
    )


@pytest.fixture
def service():
    mock = create_autospec(
        ProfileService,
        instance=True,
    )

    mock.get.return_value = result_for(ProfileData())
    mock.update.return_value = result_for(ProfileData())

    return mock


@pytest.fixture
def app(student, service):
    application = create_app()

    async def authenticate_student():
        return student

    async def provide_service():
        return service

    application.dependency_overrides[authenticate] = authenticate_student

    application.dependency_overrides[get_profile_service] = provide_service

    return application


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize("method", ["GET", "PATCH"])
@pytest.mark.parametrize(
    "account,expected_status,expected_code",
    [
        ("anonymous", 401, "not_authenticated"),
        ("owner", 403, "forbidden"),
        ("admin", 403, "forbidden"),
        ("unverified", 403, "not_verified"),
        ("suspended", 403, "account_suspended"),
    ],
)
def test_profile_endpoints_require_verified_student(
    app,
    client,
    service,
    method,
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

    kwargs = {"json": {"skills": ["Python"]}} if method == "PATCH" else {}

    response = client.request(
        method,
        PROFILE_URL,
        **kwargs,
    )

    assert response.status_code == expected_status

    assert response.json()["error"]["code"] == (expected_code)

    service.get.assert_not_awaited()
    service.update.assert_not_awaited()


@pytest.mark.parametrize("method", ["GET", "PATCH"])
def test_unconfigured_service_fails_closed(
    app,
    client,
    method,
):
    app.dependency_overrides.pop(get_profile_service)

    kwargs = {"json": {"skills": ["Python"]}} if method == "PATCH" else {}

    response = client.request(
        method,
        PROFILE_URL,
        **kwargs,
    )

    assert response.status_code == 503

    assert response.json()["error"]["code"] == ("not_configured")


def test_get_returns_current_students_profile(
    client,
    service,
    student,
):
    profile = ProfileData(
        skills=["Python", "SQL"],
        interests=["Research"],
    )

    service.get.return_value = result_for(profile)

    response = client.get(PROFILE_URL)

    assert response.status_code == 200

    assert response.json() == {
        "education": [],
        "skills": ["Python", "SQL"],
        "languages": [],
        "projects": [],
        "interests": ["Research"],
        "preferences": {
            "locations": [],
            "opportunity_types": [],
            "work_time": None,
        },
        "completeness": {
            "completed_sections": 2,
            "total_sections": 5,
            "percentage": 40,
            "qualifies_for_reward": False,
        },
    }

    service.get.assert_awaited_once_with(student.id)
    service.update.assert_not_awaited()


def test_patch_uses_authenticated_identity_and_validated_data(
    client,
    service,
    student,
):
    profile = ProfileData(
        skills=["Python", "SQL"],
    )

    service.update.return_value = result_for(profile)

    response = client.patch(
        PROFILE_URL,
        json={
            "skills": [
                "  Python  ",
                "python",
                "SQL",
            ],
        },
    )

    assert response.status_code == 200
    assert response.json()["skills"] == ["Python", "SQL"]

    assert response.json()["completeness"]["percentage"] == 20

    service.update.assert_awaited_once()

    user_id, update = service.update.await_args.args

    assert user_id == student.id
    assert isinstance(update, ProfileUpdate)
    assert update.model_fields_set == {"skills"}
    assert update.skills == ["Python", "SQL"]


@pytest.mark.parametrize(
    "payload",
    [
        {"skills": None},
        {"skills": ["   "]},
        {"education": [{"institution": "University"}]},
        {"preferences": {"unexpected": True}},
        {"user_id": str(uuid4())},
        {"credits": 1000},
        {"completeness": 100},
    ],
)
def test_invalid_patch_never_reaches_service(
    client,
    service,
    payload,
):
    response = client.patch(
        PROFILE_URL,
        json=payload,
    )

    assert response.status_code == 422

    error = response.json()["error"]

    assert error["code"] == "validation_failed"
    assert error["fields"]

    service.update.assert_not_awaited()


@pytest.mark.parametrize("method", ["GET", "PATCH"])
def test_authoritative_account_rejection_returns_403(
    client,
    service,
    method,
):
    service.get.side_effect = ProfileAccessDenied("Internal account-state detail.")

    service.update.side_effect = ProfileAccessDenied("Internal account-state detail.")

    kwargs = {"json": {"skills": ["Python"]}} if method == "PATCH" else {}

    response = client.request(
        method,
        PROFILE_URL,
        **kwargs,
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"

    assert "Internal account-state detail." not in (response.text)


def test_no_endpoint_for_arbitrary_student_profile(
    client,
    service,
):
    response = client.get(f"/profiles/{uuid4()}")

    assert response.status_code == 404

    service.get.assert_not_awaited()
    service.update.assert_not_awaited()


@pytest.mark.parametrize("method", ["GET", "PATCH"])
def test_private_profile_response_is_not_cacheable(
    client,
    service,
    student,
    method,
):
    profile = ProfileData(
        skills=["Python", "SQL"],
        interests=["Research"],
    )

    service.get.return_value = result_for(profile)
    service.update.return_value = result_for(profile)

    kwargs = {"json": {"skills": ["Python", "SQL"]}} if method == "PATCH" else {}

    response = client.request(
        method,
        PROFILE_URL,
        **kwargs,
    )

    assert response.status_code == 200

    assert response.json()["skills"] == ["Python", "SQL"]

    assert response.headers.get("Cache-Control") == "no-store"

    if method == "GET":
        service.get.assert_awaited_once_with(student.id)
        service.update.assert_not_awaited()
    else:
        service.update.assert_awaited_once()
        assert service.update.await_args.args[0] == student.id
        service.get.assert_not_awaited()
