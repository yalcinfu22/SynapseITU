"""Exercise extracted CORS and the real browser transport without a database."""

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.auth.browser import CookieTransport
from app.auth.local_cors import configure_local_cors
from app.errors import install_error_handlers

UI = "http://localhost:3000"
HEADERS = "authorization,content-type,x-synapse-request,x-synapse-session"


def app_for(transport):
    app = FastAPI()
    install_error_handlers(app)
    configure_local_cors(app, transport)

    @app.post("/write")
    async def write(request: Request):
        transport.check_request(request)
        return {"ok": True}

    return app


def preflight(client, origin, method="POST", headers=HEADERS):
    return client.options(
        "/write",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": headers,
        },
    )


@pytest.fixture
def client():
    with TestClient(
        app_for(CookieTransport(UI, True)), base_url="http://localhost:8000"
    ) as client:
        yield client


def test_local_preflight(client):
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        response = preflight(client, UI, method)
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == UI
        assert response.headers["access-control-allow-credentials"] == "true"
        allowed = response.headers["access-control-allow-headers"].lower()
        assert all(header in allowed for header in HEADERS.split(","))


@pytest.mark.parametrize(
    "origin",
    ["http://localhost:3001", "http://127.0.0.1:3000", "https://evil.example", "null"],
)
def test_other_origins_are_denied(client, origin):
    response = preflight(client, origin)
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_other_methods_and_headers_are_denied(client):
    assert preflight(client, UI, "TRACE").status_code == 400
    assert preflight(client, UI, headers="x-other").status_code == 400


def test_preflight_does_not_bypass_csrf(client):
    denied = client.post("/write", headers={"Origin": UI})
    assert denied.status_code == 403
    allowed = client.post("/write", headers={"Origin": UI, "X-Synapse-Request": "browser"})
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == UI


def test_no_cors_for_https():
    with TestClient(app_for(CookieTransport("https://synapse.example"))) as client:
        response = preflight(client, UI)
    assert "access-control-allow-origin" not in response.headers
