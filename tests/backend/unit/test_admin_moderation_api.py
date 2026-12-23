from contextlib import asynccontextmanager
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.admin import moderation_api
from app.admin.moderation_models import ReportDetails, ReportQueueItem, ReportState
from app.auth.current_user import CurrentUser, authenticate
from app.auth.tokens import AccessTokenConfig, create_access_token
from app.main import create_app

USER = UUID(int=1)
REPORT = UUID(int=2)
NOW = datetime.now(UTC)
CONFIG = AccessTokenConfig(b"M" * 32, "moderation-test", "api")
ADMIN = CurrentUser(USER, "admin", True)


def app_for(actor, repository):
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: actor
    app.include_router(
        moderation_api.moderation_router(repository, CONFIG, enqueue_notification=AsyncMock())
    )
    return app


@pytest.mark.parametrize(
    ("actor", "expected"),
    [
        (None, 401),
        (CurrentUser(USER, "student", True), 403),
        (CurrentUser(USER, "owner", True), 403),
        (CurrentUser(USER, "admin", True, True), 403),
    ],
)
def test_every_moderation_endpoint_denies_before_storage(actor, expected):
    def denied():
        pytest.fail("Unauthorized request reached repository")

    with TestClient(app_for(actor, denied)) as client:
        for method, path in [
            ("GET", "/admin/reports"),
            ("GET", f"/admin/reports/{REPORT}"),
            ("PATCH", f"/admin/reports/{REPORT}/resolution"),
        ]:
            assert (
                client.request(method, path, json={"action": "hide", "confirmed": True}).status_code
                == expected
            )


def test_reports_default_unmounted_and_openapi_is_generated():
    assert "/admin/reports" not in create_app().openapi()["paths"]
    paths = app_for(ADMIN, lambda: None).openapi()["paths"]
    assert set(paths["/admin/reports"]) == {"get"}
    assert {"401", "403", "404", "409", "422", "503"} <= paths[
        "/admin/reports/{report_id}/resolution"
    ]["patch"]["responses"].keys()


def test_queue_details_cursor_validation_and_confirmed_resolution(monkeypatch):
    item = ReportQueueItem(REPORT, NOW, UUID(int=3), None, "resolved")
    calls = []

    class Repository:
        def __init__(self, db, claims=None, enqueue_notification=None):
            self.claims = claims

        async def list_reports(self, limit, after, status, target):
            calls.append((limit, after.id, status, target))
            return (item,)

        async def read_details(self, report_id):
            if report_id == REPORT:
                return ReportDetails(item, "resolved", "Synthetic reason", USER, resolved_at=NOW)
            return None

        async def resolve(self, admin_id, report_id, plan):
            assert admin_id == self.claims.user_id == USER
            assert report_id == REPORT
            calls.append(plan(ReportState("open", item.post_id, "visible", USER, False)).status)

    @asynccontextmanager
    async def session():
        yield object()

    monkeypatch.setattr(moderation_api, "PostgresModeration", Repository)
    token = create_access_token(USER, CONFIG, now=datetime.now(UTC))
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app_for(ADMIN, session)) as client:
        assert client.get("/admin/reports", params={"after_id": str(REPORT)}).status_code == 422
        assert client.get("/admin/reports", params={"status": "other"}).status_code == 422
        response = client.get(
            "/admin/reports",
            params={
                "limit": 4,
                "status": "resolved",
                "target": "post",
                "after_id": str(REPORT),
                "after_created_at": NOW.isoformat(),
            },
        )
        assert response.status_code == 200
        assert [row["status"] for row in response.json()["items"]] == ["resolved"]
        detail = client.get(f"/admin/reports/{REPORT}")
        assert detail.headers["cache-control"] == "no-store"
        assert detail.json()["reason"] == "Synthetic reason"
        assert client.get(f"/admin/reports/{USER}").status_code == 404
        path = f"/admin/reports/{REPORT}/resolution"
        for confirmation in (False, "true"):
            assert (
                client.patch(
                    path, headers=headers, json={"action": "hide", "confirmed": confirmation}
                ).status_code
                == 422
            )
        invalid = client.patch(
            path,
            headers=headers,
            json={"action": "hide", "confirmed": True, "private-field": "value"},
        )
        assert invalid.status_code == 422
        assert "private-field" not in invalid.text
        assert client.patch(path, json={"action": "hide", "confirmed": True}).status_code == 401
        response = client.patch(path, headers=headers, json={"action": "hide", "confirmed": True})
        assert response.status_code == 200
        assert response.json()["status"] == "resolved"
        assert calls == [(4, REPORT, "resolved", "post"), "resolved"]
