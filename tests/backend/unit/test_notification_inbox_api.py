"""Recipient authorization at the HTTP boundary; no database or worker required."""

from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app
from app.notifications.api import create_notification_router
from app.notifications.service import NotificationService


@pytest.mark.parametrize(
    ("actor", "status"),
    [(None, 401), (CurrentUser(UUID(int=1), "student", True, True), 403)],
)
def test_inbox_denials_do_not_call_service(actor, status):
    service = AsyncMock(spec=NotificationService)
    app = create_app()
    app.include_router(create_notification_router(service))
    app.dependency_overrides[authenticate] = lambda: actor
    with TestClient(app) as client:
        for method, path, body in [
            ("GET", "/notifications", None),
            ("GET", "/notifications/unread-count", None),
            ("GET", "/notifications/preferences", None),
            ("PUT", f"/notifications/{UUID(int=2)}/read", None),
            ("PUT", "/notifications/preferences/answers", {"enabled": False}),
        ]:
            assert client.request(method, path, json=body).status_code == status
    assert service.mock_calls == []


def test_unread_count_uses_current_user_and_is_not_cached():
    actor = CurrentUser(UUID(int=1), "student", True)
    service = AsyncMock(spec=NotificationService)
    service.unread_count.return_value = 2
    app = create_app()
    app.include_router(create_notification_router(service))
    app.dependency_overrides[authenticate] = lambda: actor
    with TestClient(app) as client:
        response = client.get("/notifications/unread-count")
    assert response.status_code == 200
    assert response.json() == {"count": 2}
    assert response.headers["cache-control"] == "no-store"
    service.unread_count.assert_awaited_once_with(actor)
