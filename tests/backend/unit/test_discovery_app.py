"""Independent Discovery application tests (FR-40–42, NFR-27)."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.ai.errors import AITimeoutError
from app.auth.current_user import CurrentUser, authenticate
from app.discovery.main import app, create_app
from app.discovery.ports import (
    DiscoverySummary,
    OpportunityCandidate,
)
from app.discovery.service import DiscoveryService
from app.main import create_app as create_backend_app

SEARCH_URL = "/discovery/search"
INTERESTS_URL = "/discovery/interests"

STUDENT = CurrentUser(
    id=UUID(int=100),
    role="student",
    verified=True,
)

PUBLISHED_AT = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def make_candidate(index=1, **changes):
    values = {
        "opportunity_id": UUID(int=index),
        "title": "Research Assistant",
        "institution": "ITU",
        "description": "Python and robotics research.",
        "status": "open",
        "published_at": PUBLISHED_AT,
        "deadline": None,
    }

    values.update(changes)

    return OpportunityCandidate(**values)


class SyntheticSummaries:
    def __init__(self, summary):
        self.summary = summary
        self.calls = []

    async def ready(self, student_id):
        self.calls.append(student_id)

        return self.summary


class SyntheticProfiles:
    def __init__(self, interests):
        self.value = interests
        self.calls = []

    async def interests(self, student_id):
        self.calls.append(student_id)

        return self.value


class SyntheticOpportunities:
    def __init__(self, candidates):
        self.candidates = candidates
        self.calls = 0

    async def list_candidates(self):
        self.calls += 1

        if isinstance(self.candidates, Exception):
            raise self.candidates

        return self.candidates


class SyntheticSwitch:
    def __init__(self, enabled):
        self.enabled = enabled

    async def is_on(self, feature):
        assert feature == "discovery"

        return self.enabled


class TimeoutEmbedder:
    def __init__(self):
        self.calls = []

    async def embed(self, texts, *, kind, feature):
        self.calls.append((list(texts), kind, feature))

        raise AITimeoutError("Synthetic embedding timeout.")


def make_service(
    *,
    summary=None,
    interests=(),
    candidates=(),
    enabled=True,
    embedder=None,
):
    return DiscoveryService(
        summaries=SyntheticSummaries(summary),
        profiles=SyntheticProfiles(interests),
        opportunities=SyntheticOpportunities(candidates),
        switch=SyntheticSwitch(enabled),
        embedder=embedder,
    )


def make_client(
    service=None,
    *,
    user=STUDENT,
):
    application = create_app(discovery_service=service)

    application.dependency_overrides[authenticate] = lambda: user

    return TestClient(
        application,
        raise_server_exceptions=False,
    )


def assert_no_store(response):
    assert (
        "no-store"
        in response.headers.get(
            "Cache-Control",
            "",
        ).lower()
    )


def assert_error(response, status, code):
    assert response.status_code == status

    body = response.json()

    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]

    assert_no_store(response)


def test_independent_application_health_endpoint():
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200

    assert response.json() == {
        "status": "ok",
        "service": "discovery",
    }


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_default_application_requires_authentication(path):
    client = TestClient(app)

    response = client.post(path)

    assert_error(
        response,
        401,
        "not_authenticated",
    )


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_forged_identity_headers_do_not_authenticate(path):
    client = TestClient(app)

    response = client.post(
        path,
        headers={
            "X-Student-ID": str(STUDENT.id),
            "X-User-ID": str(STUDENT.id),
            "X-Role": "student",
            "X-Verified": "true",
        },
    )

    assert_error(
        response,
        401,
        "not_authenticated",
    )


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_unconfigured_application_fails_closed(path):
    client = make_client()

    response = client.post(path)

    assert_error(
        response,
        503,
        "not_configured",
    )


def test_application_instances_have_independent_configuration():
    service = make_service(
        interests=("Python",),
        candidates=[make_candidate()],
    )

    configured = make_client(service)
    unconfigured = make_client()

    first = configured.post(INTERESTS_URL)
    second = unconfigured.post(INTERESTS_URL)

    assert first.status_code == 200
    assert first.json()["outcome"] == "ok"

    assert_error(
        second,
        503,
        "not_configured",
    )


def test_discovery_has_its_own_openapi_contract():
    client = TestClient(app)

    response = client.get("/openapi.json")

    assert response.status_code == 200

    schema = response.json()

    assert set(schema["paths"]) == {
        "/health",
        SEARCH_URL,
        INTERESTS_URL,
    }

    assert "discovery" in schema["info"]["title"].lower()


def test_main_backend_does_not_mount_discovery_routes():
    backend = create_backend_app()

    client = TestClient(backend)

    paths = client.get("/openapi.json").json()["paths"]

    assert SEARCH_URL not in paths
    assert INTERESTS_URL not in paths

    assert "/ai-search/runs" in paths

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["service"] == "backend"


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_http_request_runs_real_matching_core(path):
    service = make_service(
        summary=DiscoverySummary(
            skills=("Python",),
            interests=("Robotics",),
        ),
        interests=("Python",),
        candidates=[
            make_candidate(1, status="open"),
            make_candidate(2, status="closed"),
            make_candidate(3, status="archived"),
            make_candidate(
                4,
                status="draft",
                published_at=None,
            ),
            make_candidate(
                5,
                description="Civil engineering.",
            ),
        ],
    )

    client = make_client(service)

    response = client.post(path)

    assert response.status_code == 200
    assert_no_store(response)

    data = response.json()

    assert data["outcome"] == "ok"
    assert data["mode"] == "full_text"

    assert [item["opportunity_id"] for item in data["items"]] == [
        str(UUID(int=1)),
        str(UUID(int=2)),
        str(UUID(int=3)),
    ]

    assert [item["status"] for item in data["items"]] == [
        "open",
        "closed",
        "archived",
    ]

    assert all(item["link"] == f"/opportunities/{item['opportunity_id']}" for item in data["items"])

    assert str(STUDENT.id) not in response.text


@pytest.mark.parametrize(
    ("path", "outcome"),
    [
        (SEARCH_URL, "no_cv_summary"),
        (INTERESTS_URL, "no_interests"),
    ],
)
def test_missing_data_outcomes_through_real_service(
    path,
    outcome,
):
    service = make_service()

    client = make_client(service)

    response = client.post(path)

    assert response.status_code == 200
    assert_no_store(response)

    assert response.json() == {
        "outcome": outcome,
        "mode": None,
        "items": [],
    }


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_disabled_service_does_not_access_student_data(path):
    service = make_service(enabled=False)

    client = make_client(service)

    response = client.post(path)

    assert response.status_code == 200
    assert_no_store(response)

    assert response.json() == {
        "outcome": "switch_off",
        "mode": None,
        "items": [],
    }

    assert service.summaries.calls == []
    assert service.profiles.calls == []
    assert service.opportunities.calls == 0


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_embedding_timeout_falls_back_through_http(path):
    embedder = TimeoutEmbedder()

    service = make_service(
        summary=DiscoverySummary(
            skills=("Python",),
            interests=("Robotics",),
        ),
        interests=("Python",),
        candidates=[make_candidate()],
        embedder=embedder,
    )

    client = make_client(service)

    response = client.post(path)

    assert response.status_code == 200
    assert_no_store(response)

    data = response.json()

    assert data["outcome"] == "ok"
    assert data["mode"] == "full_text"
    assert len(data["items"]) == 1

    assert len(embedder.calls) == 1

    assert embedder.calls[0][2] == "discovery"


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_internal_error_response_is_private_and_not_cached(path):
    sensitive = "student@example.com"

    service = make_service(
        summary=DiscoverySummary(
            skills=("Python",),
            interests=(),
        ),
        interests=("Python",),
        candidates=RuntimeError(sensitive),
    )

    client = make_client(service)

    response = client.post(path)

    assert_error(
        response,
        500,
        "internal_error",
    )

    assert sensitive not in response.text


@pytest.mark.parametrize(
    ("user", "code"),
    [
        (
            CurrentUser(
                id=UUID(int=101),
                role="student",
                verified=False,
            ),
            "not_verified",
        ),
        (
            CurrentUser(
                id=UUID(int=102),
                role="student",
                verified=True,
                suspended=True,
            ),
            "account_suspended",
        ),
        (
            CurrentUser(
                id=UUID(int=103),
                role="owner",
                verified=True,
            ),
            "forbidden",
        ),
        (
            CurrentUser(
                id=UUID(int=104),
                role="admin",
                verified=True,
            ),
            "forbidden",
        ),
    ],
)
@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_authorization_errors_are_not_cached(
    user,
    code,
    path,
):
    client = make_client(user=user)

    response = client.post(path)

    assert_error(
        response,
        403,
        code,
    )


def test_validation_error_is_not_cached():
    service = make_service()

    client = make_client(service)

    response = client.post(
        SEARCH_URL,
        json={"limit": 0},
    )

    assert_error(
        response,
        422,
        "validation_failed",
    )


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_unsupported_method_error_is_not_cached(path):
    client = make_client()

    response = client.get(path)

    assert_error(
        response,
        405,
        "method_not_allowed",
    )


@pytest.mark.parametrize(
    "path",
    [SEARCH_URL, INTERESTS_URL],
)
def test_unsafe_stored_data_is_rejected_without_provider_call(path):
    embedder = TimeoutEmbedder()
    sensitive = "student@example.com"

    service = make_service(
        summary=DiscoverySummary(
            skills=(sensitive,),
            interests=(),
        ),
        interests=(sensitive,),
        candidates=[make_candidate()],
        embedder=embedder,
    )

    client = make_client(service)

    response = client.post(path)

    assert_error(
        response,
        503,
        "unsafe_search_text",
    )

    assert sensitive not in response.text
    assert embedder.calls == []
    assert service.opportunities.calls == 0
