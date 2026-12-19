from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.admin.api import create_admin_router
from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app


@pytest.mark.parametrize(
    ("actor", "status"),
    [
        (None, 401),
        (CurrentUser(uuid4(), "student", True), 403),
        (CurrentUser(uuid4(), "owner", True), 403),
        (CurrentUser(uuid4(), "admin", True, True), 403),
    ],
)
def test_every_admin_operation_denies_before_repository(actor, status):
    def never_open():
        pytest.fail("Denied request opened a database session")

    app = create_app()
    app.include_router(create_admin_router(never_open))
    app.dependency_overrides[authenticate] = lambda: actor
    with TestClient(app) as client:
        uid = uuid4()
        for method, path, data in [
            ("GET", "/admin/users", None),
            ("GET", "/admin/verification-requests", None),
            (
                "PATCH",
                "/admin/verification-requests/" + "a" * 64,
                {"approved": True, "confirmed": True, "identity_checked": True},
            ),
            ("PATCH", f"/admin/users/{uid}/role", {"confirmed": True, "role": "owner"}),
            ("PATCH", f"/admin/users/{uid}/suspension", {"confirmed": True, "suspended": True}),
            ("GET", "/admin/settings", None),
            ("PATCH", "/admin/settings/monthly_limit", {"value": 3}),
            ("GET", "/admin/audit-events", None),
            ("GET", f"/admin/audit-events/{uid}", None),
        ]:
            response = client.request(method, path, json=data)
            assert response.status_code == status and "code" in response.json()["error"]


def test_review_only_router_openapi():
    app = create_app()
    assert not any(path.startswith("/admin/") for path in app.openapi()["paths"])
    app.include_router(create_admin_router(async_sessionmaker()))
    app.openapi_schema = None
    routes = app.openapi()["paths"]
    for path, methods in routes.items():
        if path.startswith("/admin/"):
            for op in methods.values():
                assert {"200", "401", "403", "422", "503"} <= op["responses"].keys()
    assert set(routes["/admin/audit-events"]) == {"get"}
