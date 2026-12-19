from contextlib import asynccontextmanager
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.admin.api import create_admin_router
from app.admin.manual_verification import ManualVerificationRequest
from app.admin.storage import AdminStore
from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app

KEY = "a" * 64
ACTOR = CurrentUser(uuid4(), "admin", True)
REQUEST = ManualVerificationRequest(
    request_id=KEY,
    user_id=uuid4(),
    name="Synthetic student",
    email="student@example.edu",
    failed_at=datetime.now(UTC),
)


@pytest.fixture
def client(monkeypatch):
    listing = AsyncMock(return_value=[REQUEST])
    decision = AsyncMock(return_value=None)
    monkeypatch.setattr(AdminStore, "manual_verification_requests", listing)
    monkeypatch.setattr(AdminStore, "decide_manual_verification", decision)

    @asynccontextmanager
    async def session():
        yield None

    app = create_app()
    app.include_router(create_admin_router(session))
    app.dependency_overrides[authenticate] = lambda: ACTOR
    with TestClient(app) as api:
        yield api, listing, decision


def test_pending_list_and_cursor(client):
    api, listing, _ = client
    response = api.get("/admin/verification-requests", params={"after": KEY, "limit": 20})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json()["items"][0]["request_id"] == KEY
    listing.assert_awaited_once_with(after=KEY, limit=20)


@pytest.mark.parametrize("approved", [True, False])
def test_confirmed_decision(client, approved):
    api, _, decision = client
    result = api.patch(
        f"/admin/verification-requests/{KEY}",
        json={"approved": approved, "confirmed": True, "identity_checked": approved},
    )
    assert result.status_code == 200
    assert result.json()["status"] == ("approved" if approved else "denied")
    decision.assert_awaited_once_with(ACTOR.id, KEY, approved=approved)


@pytest.mark.parametrize(
    "body",
    [
        {"approved": True, "confirmed": True},
        {"approved": False, "confirmed": False},
        {"approved": "true", "confirmed": True, "identity_checked": True},
        {"approved": True, "confirmed": True, "identity_checked": True, "user_id": str(uuid4())},
    ],
)
def test_refuses_unconfirmed_or_invalid_decisions(client, body):
    api, _, decision = client
    assert api.patch(f"/admin/verification-requests/{KEY}", json=body).status_code == 422
    decision.assert_not_awaited()
