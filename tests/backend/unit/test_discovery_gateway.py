"""O12 local gateway: explicit mounting, authentication, destination and response boundary."""

import json
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.discovery.gateway import (
    LOCAL_DISCOVERY_URL,
    MAX_RESPONSE_BYTES,
    DiscoveryGateway,
    create_discovery_gateway_router,
)
from app.discovery.http_boundary import DiscoveryCacheMiddleware
from app.errors import install_error_handlers
from app.main import create_app

STUDENT = CurrentUser(UUID(int=1), "student", True)
HEADERS = {"Authorization": "Bearer synthetic", "Cookie": "private=secret", "X-Student-ID": "fake"}
EMPTY = {"outcome": "empty", "mode": "full_text", "coverage_degraded": False, "items": []}


def application(handler, user=STUDENT, *, root_path=""):
    app = FastAPI()
    install_error_handlers(app)
    app.add_middleware(DiscoveryCacheMiddleware)
    app.include_router(
        create_discovery_gateway_router(DiscoveryGateway(transport=httpx.MockTransport(handler)))
    )
    app.dependency_overrides[authenticate] = lambda: user
    return TestClient(app, root_path=root_path)


def test_gateway_default_disabled_and_auth_required():
    assert DiscoveryGateway.from_env({}) is None
    assert DiscoveryGateway.from_env({"SYNAPSEITU_DISCOVERY_GATEWAY_ENABLED": "1"}) is not None
    with pytest.raises(ValueError):
        DiscoveryGateway.from_env({"SYNAPSEITU_DISCOVERY_GATEWAY_ENABLED": "true"})
    with pytest.raises(ValueError, match="authentication"):
        create_app(discovery_gateway=DiscoveryGateway())
    assert "/discovery/availability" not in create_app().openapi()["paths"]


@pytest.mark.parametrize(
    ("user", "status"),
    [
        (None, 401),
        (CurrentUser(UUID(int=2), "owner", True), 403),
        (CurrentUser(UUID(int=2), "student", False), 403),
        (CurrentUser(UUID(int=2), "student", True, True), 403),
    ],
)
def test_no_upstream_dispatch_for_unauthorized_identity(user, status):
    def handler(request):
        pytest.fail("Unauthorized request reached Discovery")

    response = application(handler, user).post("/discovery/search", headers=HEADERS)
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("operation", ["availability", "search", "interests"])
@pytest.mark.parametrize("prefix", ["", "/backend"])
def test_gateway_unauthorized_response_is_not_cached_under_root_path(operation, prefix):
    def handler(request):
        pytest.fail("Unauthorized request reached Discovery")

    client = application(handler, None, root_path=prefix)
    response = client.post(f"{prefix}/discovery/{operation}")
    assert response.status_code == 401
    assert response.headers.get("cache-control") == "no-store"


@pytest.mark.parametrize("path", ["/discovery/availability", "/backend/discovery/availability"])
def test_gateway_root_path_preserves_success_and_unrelated_routes(path):
    client = application(
        lambda _: httpx.Response(200, json={"enabled": True}), root_path="/backend"
    )
    response = client.post(path, headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {"enabled": True}
    assert response.headers.get("cache-control") == "no-store"
    unrelated = client.get("/backend/openapi.json")
    assert unrelated.status_code == 200
    assert "cache-control" not in unrelated.headers


def test_gateway_root_path_contains_unexpected_failure():
    def handler(request):
        raise RuntimeError("private synthetic marker")

    client = application(handler, root_path="/backend")
    response = client.post("/backend/discovery/availability", headers=HEADERS)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert response.headers.get("cache-control") == "no-store"
    assert "private synthetic marker" not in response.text


def test_gateway_forwards_only_approved_bearer_json_and_paths():
    calls = []

    def handler(request):
        calls.append(request)
        assert request.headers["authorization"] == "Bearer synthetic"
        assert request.headers.get("cookie") is None
        assert request.headers.get("x-student-id") is None
        assert request.headers.get("accept-encoding") == "identity"
        assert request.url.query == b""
        if request.url.path.endswith("/availability"):
            assert not request.content
            return httpx.Response(
                200, json={"enabled": True}, headers={"Set-Cookie": "never=forward"}
            )
        if request.url.path.endswith("/search"):
            assert json.loads(request.content) == {"limit": 5}
        else:
            assert not request.content
        return httpx.Response(200, json=EMPTY)

    client = application(handler)
    availability = client.post("/discovery/availability", headers=HEADERS)
    assert availability.json() == {"enabled": True}
    assert availability.headers.get("set-cookie") is None
    assert availability.headers["cache-control"] == "no-store"
    assert (
        client.post("/discovery/search?private=ignored", json={"limit": 5}, headers=HEADERS).json()
        == EMPTY
    )
    assert (
        client.post("/discovery/interests", json={"student_id": "fake"}, headers=HEADERS).json()
        == EMPTY
    )
    assert [str(call.url) for call in calls] == [
        LOCAL_DISCOVERY_URL + "/discovery/availability",
        LOCAL_DISCOVERY_URL + "/discovery/search",
        LOCAL_DISCOVERY_URL + "/discovery/interests",
    ]
    assert client.get("/discovery/search", headers=HEADERS).status_code == 405
    assert client.post("/discovery/other", headers=HEADERS).status_code == 404
    assert (
        client.post("/discovery/search", json={"student_id": "fake"}, headers=HEADERS).status_code
        == 422
    )
    assert len(calls) == 3


def test_gateway_preserves_canonical_result_link():
    opportunity_id = str(UUID(int=42))
    item = {
        "opportunity_id": opportunity_id,
        "title": "Python",
        "institution": "ITU",
        "status": "archived",
        "deadline": None,
        "link": f"/opportunities/{opportunity_id}",
    }
    data = {"outcome": "ok", "mode": "full_text", "coverage_degraded": False, "items": [item]}
    client = application(lambda _: httpx.Response(200, json=data))
    assert client.post("/discovery/search", headers=HEADERS).json() == data


@pytest.mark.parametrize(
    "upstream",
    [
        httpx.Response(302, headers={"Location": "https://example.test/private"}),
        httpx.Response(200, json={"enabled": "true"}),
        httpx.Response(
            200,
            content=b"x" * (MAX_RESPONSE_BYTES + 1),
            headers={"Content-Type": "application/json"},
        ),
        httpx.Response(200, json={"enabled": True, "private": "secret"}),
        httpx.Response(200, content=b"not-json", headers={"Content-Type": "application/json"}),
        httpx.Response(200, content=b"{}", headers={"Content-Type": "text/html"}),
    ],
)
def test_malformed_redirect_or_oversized_upstream_is_sanitized(upstream):
    calls = []

    def handler(request):
        calls.append(request)
        return upstream

    response = application(handler).post("/discovery/availability", headers=HEADERS)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "discovery_unavailable"
    assert response.headers["cache-control"] == "no-store"
    assert "secret" not in response.text
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "not_authenticated"),
        (403, "account_suspended"),
        (409, "browser_session_changed"),
        (503, "discovery_capacity"),
    ],
)
def test_known_error_code_not_upstream_message_or_headers(status, code):
    client = application(
        lambda _: httpx.Response(
            status,
            json={"error": {"code": code, "message": "private@example.test"}},
            headers={"Set-Cookie": "private=secret"},
        )
    )
    response = client.post("/discovery/interests", headers=HEADERS)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "private" not in response.text
    assert response.headers.get("set-cookie") is None


def test_connection_failure_does_not_retry():
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ConnectError("private provider message")

    response = application(handler).post("/discovery/interests", headers=HEADERS)
    assert response.status_code == 503
    assert len(calls) == 1
    assert "private" not in response.text


def test_explicit_gateway_rejects_wrong_public_link():
    item = {
        "opportunity_id": str(UUID(int=42)),
        "title": "Python",
        "institution": "ITU",
        "status": "open",
        "deadline": None,
        "link": "https://example.test/invalid",
    }
    data = {"outcome": "ok", "mode": "full_text", "coverage_degraded": False, "items": [item]}
    response = application(lambda _: httpx.Response(200, json=data)).post(
        "/discovery/search", headers=HEADERS
    )
    assert response.status_code == 503
