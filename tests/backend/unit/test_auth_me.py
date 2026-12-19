from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.auth.api import session_router
from app.auth.browser import CookieTransport
from app.auth.current_user import CurrentUser
from app.errors import ApiError
from app.main import create_app

USER = CurrentUser(UUID(int=5), "student", True)
BEARER = {"Authorization": "Bearer token"}


def client_for(resolve):
    app = create_app()

    @asynccontextmanager
    async def factory():
        yield SimpleNamespace(resolve=resolve)

    app.state.auth_service_factory = factory
    app.include_router(session_router(CookieTransport("https://synapse.example")))
    return TestClient(app)


async def current(_token):
    return USER


def test_me_returns_the_frontend_user_shape_without_caching():
    response = client_for(current).get("/auth/sessions/me", headers=BEARER)
    assert response.status_code == 200
    assert response.json() == {
        "id": str(USER.id),
        "role": "student",
        "verified": True,
        "suspended": False,
    }
    assert response.headers["cache-control"] == "no-store"


def test_me_requires_a_live_session():
    assert client_for(current).get("/auth/sessions/me").status_code == 401  # No credential.

    async def revoked(_token):
        raise ApiError(401, "not_authenticated", "Log in to continue.")

    assert client_for(revoked).get("/auth/sessions/me", headers=BEARER).status_code == 401

    async def retired(_token):
        return None

    assert client_for(retired).get("/auth/sessions/me", headers=BEARER).status_code == 401


def test_me_refuses_a_suspended_account_and_reports_unavailable_storage():
    async def suspended(_token):
        return CurrentUser(USER.id, "student", True, True)

    denied = client_for(suspended).get("/auth/sessions/me", headers=BEARER)
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "account_suspended"
    unconfigured = create_app()
    unconfigured.include_router(session_router(CookieTransport("https://synapse.example")))
    with TestClient(unconfigured) as client:
        assert client.get("/auth/sessions/me", headers=BEARER).status_code == 503


@pytest.mark.parametrize("method", ["post", "put", "delete"])
def test_me_is_read_only(method):
    response = getattr(client_for(current), method)("/auth/sessions/me", headers=BEARER)
    assert response.status_code in (404, 405)
