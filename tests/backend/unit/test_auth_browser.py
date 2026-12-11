from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.auth.api import recovery_router, registration_router, session_router
from app.auth.browser import CookieTransport
from app.auth.lifecycle import TokenPair
from app.auth.tokens import generate_opaque_token
from app.errors import ApiError
from app.main import create_app

ORIGIN = "https://synapse.example"
SID = UUID("a0000000-0000-4000-8000-000000000001")
HEADERS = {"Origin": ORIGIN, "X-Synapse-Request": "browser", "X-Synapse-Session": str(SID)}


@pytest.fixture
def browser():
    transport = CookieTransport(ORIGIN)
    service = AsyncMock()
    service.login.return_value = TokenPair("first-access", generate_opaque_token(), SID)
    service.refresh.return_value = TokenPair("next-access", generate_opaque_token(), SID)

    @asynccontextmanager
    async def factory():
        yield service

    app = create_app()
    app.state.auth_service_factory = factory
    app.include_router(session_router(transport))
    sessions = async_sessionmaker()
    app.include_router(registration_router(sessions, AsyncMock(), transport))
    app.include_router(recovery_router(sessions, b"R" * 32, AsyncMock(), transport))
    with TestClient(app, base_url=ORIGIN) as client:
        yield client, service


def login(client, headers=HEADERS):
    return client.post(
        "/auth/sessions",
        json={"email": "a@example.edu", "password": "sample password"},
        headers=headers,
    )


@pytest.mark.parametrize(
    "origin",
    [
        None,
        "",
        "null",
        "http://site.example",
        "https://*.example",
        "https://user@site.example",
        "https://site.example/",
        "https://site.example?q=1",
        "https://site.example#fragment",
        "https://site.example:443",
        "https://site.example:65536",
    ],
)
def test_invalid_configuration_fails_closed(origin):
    with pytest.raises(ValueError):
        CookieTransport(origin)


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": ORIGIN},
        {"X-Synapse-Request": "browser"},
        {**HEADERS, "Origin": "null"},
        {**HEADERS, "Origin": "https://sibling.example"},
        {**HEADERS, "Origin": ORIGIN + ".untrusted.test"},
        {**HEADERS, "Host": "other.example"},
        {**HEADERS, "X-Synapse-Request": "wrong"},
        [*HEADERS.items(), ("Origin", ORIGIN)],
        [*HEADERS.items(), ("X-Synapse-Request", "browser")],
    ],
)
def test_rejects_untrusted_or_ambiguous_request_before_login(browser, headers):
    client, service = browser
    response = login(client, headers)
    assert response.status_code == 403 and "set-cookie" not in response.headers
    service.login.assert_not_awaited()


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/auth/sessions/refresh", None),
        ("DELETE", "/auth/sessions/current", None),
        (
            "POST",
            "/auth/registrations",
            {"email": "a@example.edu", "name": "A", "role": "student", "password": "synthetic pw"},
        ),
        ("POST", "/auth/password-resets", {"email": "a@example.edu"}),
        ("POST", "/auth/password-resets/complete", {"token": "unused", "password": "synthetic pw"}),
    ],
)
def test_all_credential_changes_require_csrf_header(browser, method, path, body):
    client, service = browser
    response = client.request(method, path, json=body, headers={"Origin": ORIGIN})
    assert response.status_code == 403 and "set-cookie" not in response.headers
    service.refresh.assert_not_awaited()
    service.logout.assert_not_awaited()


def test_secure_cookie_rotation_and_matched_deletion(browser, caplog):
    client, service = browser
    response = login(client)
    cookie = response.headers["set-cookie"].split("; ")
    raw = service.login.return_value.refresh_token
    assert cookie[0] == "__Host-synapse-refresh=" + raw
    assert set(cookie[1:]) == {"HttpOnly", "Path=/", "SameSite=strict", "Secure"}
    assert raw not in response.text and response.headers["cache-control"] == "no-store"
    refreshed = client.post("/auth/sessions/refresh", headers=HEADERS)
    service.refresh.assert_awaited_once_with(raw, expected_session=SID)
    assert refreshed.json()["access_token"] == "next-access"
    result = client.delete("/auth/sessions/current", headers=HEADERS)
    service.logout.assert_awaited_once_with(
        service.refresh.return_value.refresh_token, expected_session=SID
    )
    assert result.status_code == 204
    deleted = result.headers["set-cookie"]
    assert all(
        flag in deleted
        for flag in (
            "__Host-synapse-refresh=",
            "Max-Age=0",
            "Path=/",
            "HttpOnly",
            "Secure",
            "SameSite=strict",
        )
    )
    assert not client.cookies and raw not in caplog.text


@pytest.mark.parametrize(
    ("method", "path"), [("POST", "/auth/sessions/refresh"), ("DELETE", "/auth/sessions/current")]
)
def test_ambiguous_or_missing_family_leaves_cookie_and_session_intact(browser, method, path):
    client, service = browser
    login(client)
    base = [("Origin", ORIGIN), ("X-Synapse-Request", "browser")]
    for values in ([], ["bad"], [str(SID), str(SID)]):
        headers = base + [("X-Synapse-Session", value) for value in values]
        result = client.request(method, path, headers=headers)
        assert result.status_code == 409 and "set-cookie" not in result.headers
    service.refresh.assert_not_awaited()
    service.logout.assert_not_awaited()


@pytest.mark.parametrize(
    ("method", "path"), [("POST", "/auth/sessions/refresh"), ("DELETE", "/auth/sessions/current")]
)
def test_cookie_cleared_only_on_trusted_terminal_denial(browser, method, path):
    client, service = browser
    login(client)
    action = service.refresh if method == "POST" else service.logout
    for status in (503, 401):
        action.side_effect = ApiError(status, "session_error", "Session unavailable.")
        result = client.request(method, path, headers=HEADERS)
        assert result.status_code == status
        assert result.json() == {
            "error": {"code": "session_error", "message": "Session unavailable."}
        }
        assert ("set-cookie" in result.headers) == (status == 401)
    assert not client.cookies


def test_refresh_requires_one_cookie_and_https_target(browser):
    client, service = browser
    raw = generate_opaque_token()
    for value in (
        "",
        "__Host-synapse-refresh=invalid",
        f"__Host-synapse-refresh={raw}; __Host-synapse-refresh={raw}",
    ):
        res = client.post("/auth/sessions/refresh", headers={**HEADERS, "Cookie": value})
        assert res.status_code == 401
    assert client.post("/auth/sessions/refresh?token=unused", headers=HEADERS).status_code == 403
    assert (
        client.post(
            "http://synapse.example/auth/sessions/refresh",
            headers={**HEADERS, "X-Forwarded-Proto": "https"},
        ).status_code
        == 403
    )
    service.refresh.assert_not_awaited()


@pytest.mark.parametrize(
    ("status", "code"), [(401, "invalid_credentials"), (403, "account_suspended")]
)
def test_trusted_failed_login_clears_prior_browser_cookie(browser, status, code):
    client, service = browser
    assert login(client).status_code == 201
    service.login.side_effect = ApiError(status, code, "Login denied.")
    response = login(client)
    assert response.status_code == status and response.json()["error"]["code"] == code
    service.retire_browser_session.assert_awaited_once_with(
        service.login.return_value.refresh_token
    )
    assert "Max-Age=0" in response.headers["set-cookie"] and not client.cookies


def test_loopback_profile_is_explicit_and_isolated():
    with pytest.raises(ValueError):
        CookieTransport(ORIGIN, local_development=True)
    local = CookieTransport("http://localhost:3000", local_development=True)
    from fastapi import Response

    response = Response()
    local.set_refresh(response, generate_opaque_token())
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("synapse-local-refresh=") and "Secure" not in cookie
    assert "Path=/auth/sessions" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie


def test_local_compose_origins_in_an_isolated_app():
    from fastapi.middleware.cors import CORSMiddleware

    ui = "http://localhost:3000"
    service = AsyncMock()
    service.login.return_value = TokenPair("synthetic-access", generate_opaque_token(), SID)

    @asynccontextmanager
    async def factory():
        yield service

    app = create_app()
    app.state.auth_service_factory = factory
    app.include_router(session_router(CookieTransport(ui, local_development=True)))
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[ui],
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Synapse-Request", "X-Synapse-Session"],
    )
    with TestClient(app, base_url="http://localhost:8000") as client:
        preflight = client.options(
            "/auth/sessions",
            headers={
                "Origin": ui,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,x-synapse-request,x-synapse-session",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == ui
        assert preflight.headers["access-control-allow-credentials"] == "true"
        assert login(client, {"Origin": ui, "X-Synapse-Request": "browser"}).status_code == 201
        assert login(client, {"Origin": ORIGIN, "X-Synapse-Request": "browser"}).status_code == 403
        service.login.assert_awaited_once()
