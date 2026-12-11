import pytest
from fastapi.testclient import TestClient
from test_runtime_composition import ENV, engine  # noqa: F401

from app.main import create_app
from app.runtime import RuntimeConfig

LOCAL = ENV | {
    "SYNAPSEITU_LOCAL_DEVELOPMENT": "1",
    "SYNAPSEITU_PUBLIC_ORIGIN": "http://localhost:3000",
}
UI = "http://localhost:3000"
HEADERS = "authorization,content-type,x-synapse-request,x-synapse-session"


def preflight(client, origin, method="PATCH", headers=HEADERS):
    return client.options(
        "/notifications/preferences/answers",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": headers,
        },
    )


def test_local_preflight_allows_only_the_ui_origin_with_credentials(engine):  # noqa: F811
    with TestClient(create_app(runtime=RuntimeConfig.from_env(LOCAL))) as client:
        ok = preflight(client, UI)
        assert ok.status_code == 200
        assert ok.headers["access-control-allow-origin"] == UI
        assert ok.headers["access-control-allow-credentials"] == "true"
        allowed = ok.headers["access-control-allow-headers"].lower()
        assert all(h in allowed for h in HEADERS.split(","))
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            assert preflight(client, UI, method).status_code == 200


@pytest.mark.parametrize(
    "origin",
    [
        "http://localhost:3001",
        "http://127.0.0.1:3000",
        "https://localhost:3000",
        "https://evil.example",
        "null",
    ],
)
def test_local_preflight_rejects_other_origins(engine, origin):  # noqa: F811
    with TestClient(create_app(runtime=RuntimeConfig.from_env(LOCAL))) as client:
        response = preflight(client, origin)
        assert response.status_code == 400
        assert "access-control-allow-origin" not in response.headers


def test_local_preflight_rejects_unlisted_headers_and_methods(engine):  # noqa: F811
    with TestClient(create_app(runtime=RuntimeConfig.from_env(LOCAL))) as client:
        assert preflight(client, UI, headers="x-other").status_code == 400
        assert preflight(client, UI, "TRACE").status_code == 400


def test_cors_does_not_replace_the_cookie_transport_checks(engine):  # noqa: F811
    with TestClient(create_app(runtime=RuntimeConfig.from_env(LOCAL))) as client:
        # Allowed origin but wrong Host (TestClient uses http://testserver) and no CSRF marker.
        response = client.post(
            "/auth/password-resets", headers={"Origin": UI}, json={"email": "a@example.com"}
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"
        assert response.headers["access-control-allow-origin"] == UI
        denied = client.post(
            "/auth/password-resets",
            headers={"Origin": "https://evil.example"},
            json={"email": "a@example.com"},
        )
        assert denied.status_code == 403
        assert "access-control-allow-origin" not in denied.headers


def test_there_is_no_cors_outside_local_development_or_when_disabled(engine):  # noqa: F811
    with TestClient(create_app(runtime=RuntimeConfig.from_env(ENV))) as client:
        response = preflight(client, "https://synapse.example")
        assert "access-control-allow-origin" not in response.headers
    with TestClient(create_app()) as client:
        assert "access-control-allow-origin" not in preflight(client, UI).headers
