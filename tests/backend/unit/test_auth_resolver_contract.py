"""Migration-independent authentication resolver contract; synthetic users only."""

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Annotated
from uuid import UUID

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, get_current_user, get_optional_user
from app.errors import install_error_handlers


def make_app(user=None, *, configured=True):
    app = FastAPI()
    install_error_handlers(app)
    events = []

    async def resolve(token):
        events.append(token)
        return user

    @asynccontextmanager
    async def factory():
        events.append("enter")
        try:
            yield SimpleNamespace(resolve=resolve)
        finally:
            events.append("exit")

    if configured:
        app.state.auth_service_factory = factory

    @app.get("/required")
    async def required(current: Annotated[CurrentUser, Depends(get_current_user)]):
        return {"id": str(current.id)}

    @app.get("/optional")
    async def optional(current: Annotated[CurrentUser | None, Depends(get_optional_user)]):
        return {"id": str(current.id) if current else None}

    return app, events


def test_no_credential_remains_anonymous():
    app, events = make_app(configured=False)
    with TestClient(app) as client:
        assert client.get("/required").status_code == 401
        assert client.get("/optional").json() == {"id": None}
    assert events == []


def test_unconfigured_resolver_fails_closed():
    app, _ = make_app(configured=False)
    with TestClient(app) as client:
        response = client.get("/required", headers={"Authorization": "Bearer synthetic"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "not_configured"


@pytest.mark.parametrize("header", ["Basic synthetic", "Bearer", "Bearer a b"])
def test_malformed_credential_never_calls_resolver(header):
    app, events = make_app()
    with TestClient(app) as client:
        assert client.get("/required", headers={"Authorization": header}).status_code == 401
    assert events == []


def test_duplicate_authorization_headers_rejected():
    app, events = make_app()
    with TestClient(app) as client:
        response = client.get(
            "/required",
            headers=[("Authorization", "Bearer first"), ("Authorization", "Bearer second")],
        )
    assert response.status_code == 401
    assert events == []


@pytest.mark.parametrize("state, status", [("live", 200), ("revoked", 401), ("suspended", 403)])
def test_authoritative_resolution_and_context_cleanup(state, status):
    user = (
        None
        if state == "revoked"
        else CurrentUser(UUID(int=1), "student", True, state == "suspended")
    )
    app, events = make_app(user)
    with TestClient(app) as client:
        response = client.get("/required", headers={"Authorization": "Bearer synthetic"})
        assert response.status_code == status
        if state == "live":
            assert response.json() == {"id": str(UUID(int=1))}
    assert events == ["enter", "synthetic", "exit"]
