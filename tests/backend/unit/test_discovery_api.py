"""Discovery HTTP contract and authorization tests (FR-40–42)."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.discovery.api import router
from app.discovery.models import DiscoveryItem, DiscoveryOut
from app.discovery.privacy import UnsafeSearchText
from app.errors import ApiError, install_error_handlers

SEARCH_URL = "/discovery/search"
INTERESTS_URL = "/discovery/interests"

STUDENT = CurrentUser(
    id=UUID(int=100),
    role="student",
    verified=True,
)

UNVERIFIED = CurrentUser(
    id=UUID(int=101),
    role="student",
    verified=False,
)

SUSPENDED = CurrentUser(
    id=UUID(int=102),
    role="student",
    verified=True,
    suspended=True,
)

OWNER = CurrentUser(
    id=UUID(int=103),
    role="owner",
    verified=True,
)

ADMIN = CurrentUser(
    id=UUID(int=104),
    role="admin",
    verified=True,
)

OTHER_STUDENT_ID = UUID(int=999)

OPPORTUNITY_ID = UUID(int=1)

DEADLINE = datetime(2027, 1, 15, 12, 0, tzinfo=UTC)


def make_result(
    *,
    status="open",
    mode="full_text",
):
    return DiscoveryOut(
        outcome="ok",
        mode=mode,
        items=[
            DiscoveryItem(
                opportunity_id=OPPORTUNITY_ID,
                title="Research Assistant",
                institution="ITU",
                status=status,
                deadline=DEADLINE,
            )
        ],
    )


class RecordingService:
    """Record service calls without production data access."""

    def __init__(self, result=None, error=None):
        self.result = make_result() if result is None else result
        self.error = error
        self.calls = []

    async def search(self, student_id, *, limit=10):
        self.calls.append(("search", student_id, limit))

        if self.error is not None:
            raise self.error

        return self.result

    async def discover_interests(self, student_id):
        self.calls.append(("interests", student_id))

        if self.error is not None:
            raise self.error

        return self.result


def make_client(
    *,
    user=STUDENT,
    configured=True,
    result=None,
    error=None,
):
    app = FastAPI()

    install_error_handlers(app)

    service = RecordingService(
        result=result,
        error=error,
    )

    if configured:
        app.state.discovery_service = service

    app.dependency_overrides[authenticate] = lambda: user

    app.include_router(router)

    client = TestClient(
        app,
        raise_server_exceptions=False,
    )

    return client, service


def error_code(response):
    data = response.json()

    assert set(data) == {"error"}
    assert data["error"]["message"]

    return data["error"]["code"]


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
@pytest.mark.parametrize(
    ("user", "status", "code"),
    [
        (None, 401, "not_authenticated"),
        (UNVERIFIED, 403, "not_verified"),
        (SUSPENDED, 403, "account_suspended"),
        (OWNER, 403, "forbidden"),
        (ADMIN, 403, "forbidden"),
    ],
)
def test_unauthorized_requests_never_reach_service(
    path,
    user,
    status,
    code,
):
    client, service = make_client(user=user)

    response = client.post(path)

    assert response.status_code == status
    assert error_code(response) == code
    assert service.calls == []


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_unconfigured_service_returns_503(path):
    client, service = make_client(configured=False)

    response = client.post(path)

    assert response.status_code == 503
    assert error_code(response) == "not_configured"
    assert service.calls == []


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_authentication_precedes_configuration(path):
    client, service = make_client(
        user=None,
        configured=False,
    )

    response = client.post(path)

    assert response.status_code == 401
    assert error_code(response) == "not_authenticated"
    assert service.calls == []


def test_cv_search_uses_default_limit_without_body():
    client, service = make_client()

    response = client.post(SEARCH_URL)

    assert response.status_code == 200

    assert service.calls == [("search", str(STUDENT.id), 10)]


def test_cv_search_accepts_empty_object():
    client, service = make_client()

    response = client.post(
        SEARCH_URL,
        json={},
    )

    assert response.status_code == 200

    assert service.calls == [("search", str(STUDENT.id), 10)]


@pytest.mark.parametrize(
    "limit",
    [1, 5, 20],
)
def test_cv_search_passes_requested_limit(limit):
    client, service = make_client()

    response = client.post(
        SEARCH_URL,
        json={"limit": limit},
    )

    assert response.status_code == 200

    assert service.calls == [("search", str(STUDENT.id), limit)]


@pytest.mark.parametrize(
    "body",
    [
        {"limit": 0},
        {"limit": -1},
        {"limit": 21},
        {"limit": True},
        {"limit": "10"},
        {"limit": 2.5},
        {"limit": None},
        {"unexpected": "value"},
        {"student_id": str(OTHER_STUDENT_ID)},
        {"cv_text": "Private CV content"},
    ],
)
def test_invalid_search_body_returns_422(body):
    client, service = make_client()

    response = client.post(
        SEARCH_URL,
        json=body,
    )

    assert response.status_code == 422
    assert error_code(response) == "validation_failed"
    assert service.calls == []


def test_malformed_json_returns_standard_validation_error():
    client, service = make_client()

    response = client.post(
        SEARCH_URL,
        content="{invalid",
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert error_code(response) == "validation_failed"
    assert service.calls == []


def test_interests_search_requires_no_request_body():
    client, service = make_client()

    response = client.post(INTERESTS_URL)

    assert response.status_code == 200

    assert service.calls == [("interests", str(STUDENT.id))]


@pytest.mark.parametrize(
    ("path", "expected_call"),
    [
        (
            SEARCH_URL,
            ("search", str(STUDENT.id), 10),
        ),
        (
            INTERESTS_URL,
            ("interests", str(STUDENT.id)),
        ),
    ],
)
def test_client_cannot_override_authenticated_identity(
    path,
    expected_call,
):
    client, service = make_client()

    response = client.post(
        path,
        params={"student_id": str(OTHER_STUDENT_ID)},
        headers={"X-Student-ID": str(OTHER_STUDENT_ID)},
    )

    assert response.status_code == 200
    assert service.calls == [expected_call]


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
@pytest.mark.parametrize(
    "status",
    ["open", "closed", "archived"],
)
def test_successful_response_matches_public_contract(
    path,
    status,
):
    client, _ = make_client(result=make_result(status=status))

    response = client.post(path)

    assert response.status_code == 200

    data = response.json()

    assert set(data) == {
        "outcome",
        "mode",
        "items",
        "coverage_degraded",
    }
    assert data["coverage_degraded"] is False

    assert data["outcome"] == "ok"
    assert data["mode"] == "full_text"

    assert data["items"] == [
        {
            "opportunity_id": str(OPPORTUNITY_ID),
            "title": "Research Assistant",
            "institution": "ITU",
            "status": status,
            "deadline": "2027-01-15T12:00:00Z",
            "link": (f"/opportunities/{OPPORTUNITY_ID}"),
        }
    ]


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_similarity_mode_is_preserved(path):
    client, _ = make_client(result=make_result(mode="similarity"))

    response = client.post(path)

    assert response.status_code == 200
    assert response.json()["mode"] == "similarity"


@pytest.mark.parametrize(
    ("path", "outcome", "mode"),
    [
        (SEARCH_URL, "no_cv_summary", None),
        (SEARCH_URL, "switch_off", None),
        (INTERESTS_URL, "no_interests", None),
        (INTERESTS_URL, "switch_off", None),
        (SEARCH_URL, "empty", "similarity"),
        (SEARCH_URL, "empty", "full_text"),
        (INTERESTS_URL, "empty", "similarity"),
        (INTERESTS_URL, "empty", "full_text"),
    ],
)
def test_alternative_outcomes_are_successful_responses(
    path,
    outcome,
    mode,
):
    client, _ = make_client(
        result=DiscoveryOut(
            outcome=outcome,
            mode=mode,
        )
    )

    response = client.post(path)

    assert response.status_code == 200

    assert response.json() == {
        "outcome": outcome,
        "mode": mode,
        "items": [],
        "coverage_degraded": False,
    }


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_unsafe_data_returns_generic_service_error(path):
    sensitive = "student@example.com"

    client, _ = make_client(error=UnsafeSearchText(sensitive))

    response = client.post(path)

    assert response.status_code == 503
    assert error_code(response) == "unsafe_search_text"
    assert sensitive not in response.text


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_explicit_service_unavailability_remains_503(path):
    client, _ = make_client(
        error=ApiError(
            503,
            "discovery_unavailable",
            "Discovery is temporarily unavailable.",
        )
    )

    response = client.post(path)

    assert response.status_code == 503
    assert error_code(response) == "discovery_unavailable"


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_unexpected_errors_do_not_expose_private_data(path):
    sensitive = "student@example.com"

    client, _ = make_client(error=RuntimeError(sensitive))

    response = client.post(path)

    assert response.status_code == 500
    assert error_code(response) == "internal_error"
    assert sensitive not in response.text


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_successful_private_response_is_not_cached(path):
    client, _ = make_client()

    response = client.post(path)

    assert response.status_code == 200

    assert "no-store" in response.headers["Cache-Control"].lower()


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_get_method_is_not_supported(path):
    client, service = make_client()

    response = client.get(path)

    assert response.status_code == 405
    assert error_code(response) == "method_not_allowed"
    assert service.calls == []


def test_openapi_matches_discovery_contract():
    client, _ = make_client()

    response = client.get("/openapi.json")

    assert response.status_code == 200

    paths = response.json()["paths"]

    assert set(paths) == {
        "/discovery/availability",
        SEARCH_URL,
        INTERESTS_URL,
    }

    search = paths[SEARCH_URL]["post"]
    interests = paths[INTERESTS_URL]["post"]

    assert {
        "200",
        "401",
        "403",
        "422",
        "503",
    } <= set(search["responses"])

    assert {
        "200",
        "401",
        "403",
        "503",
    } <= set(interests["responses"])

    assert "requestBody" in search
    assert "requestBody" not in interests
