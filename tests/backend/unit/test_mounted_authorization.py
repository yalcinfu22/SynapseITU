"""Authorization of the routes that ``create_app`` mounts today (D4 evidence, NFR-03).

Only the real application is exercised, with synthetic users. ``authenticate`` is replaced the same
way the other API tests do it, so ``get_current_user`` and the role rules still run. Routes of
unmerged modules are not covered here: see docs/security/endpoint-authorization-matrix.md.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.service import OpportunityService

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
ITU = uuid4()
OWNER = CurrentUser(id=uuid4(), role="owner", verified=True)
OTHER_OWNER = CurrentUser(id=uuid4(), role="owner", verified=True)
STUDENT = CurrentUser(id=uuid4(), role="student", verified=True)
ADMIN = CurrentUser(id=uuid4(), role="admin", verified=True)
SUSPENDED = CurrentUser(id=uuid4(), role="owner", verified=True, suspended=True)

# Routes public by design: liveness, opportunity and board reads, search and verification.
PUBLIC = {
    ("GET", "/health"),
    ("GET", "/institutions"),
    ("GET", "/institutions/{institution_id}"),
    ("GET", "/suggestions"),
    ("GET", "/knowledge-search"),
    ("GET", "/opportunities/{opportunity_id}"),
    ("GET", "/opportunities/{opportunity_id}/members"),
    ("POST", "/auth/verify"),
    ("GET", "/boards/general"),
    ("GET", "/boards/institutions/{institution_id}"),
    ("GET", "/boards/opportunities/{opportunity_id}"),
    ("GET", "/boards/{board_id}/threads"),
    ("GET", "/posts/{post_id}"),
}
PUBLIC_DOCUMENTATION = {("GET", "/docs"), ("GET", "/docs/oauth2-redirect")}
STUDENT_ONLY = [("GET", "/eligibility/opportunities"), ("POST", "/ai-search/runs")]


def service():
    return OpportunityService(InMemoryOpportunityRepository(institutions=[ITU]), clock=lambda: NOW)


def api_routes(routes):
    """Every APIRoute below the given routes. FastAPI wraps included routers in an object that
    keeps them in ``original_router``; this walks into it, so no router list is kept by hand."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            yield from api_routes(route.original_router.routes)


def routes(app):
    """(method, path, route) of the mounted API."""
    return [
        (method, route.path, route)
        for route in api_routes(app.routes)
        for method in sorted(route.methods - {"HEAD", "OPTIONS"})
    ]


def dependency_names(dependant):
    names = set()
    for sub in dependant.dependencies:
        names.add(getattr(sub.call, "__name__", ""))
        names |= dependency_names(sub)
    return names


def url(path):
    return (
        path.replace("{opportunity_id}", str(uuid4()))
        .replace("{institution_id}", str(uuid4()))
        .replace("{application_id}", str(uuid4()))
        .replace("{request_id}", str(uuid4()))
    )


def call(client, method, path, **kwargs):
    body = {} if method in {"POST", "PATCH", "PUT"} else None
    return client.request(method, url(path), json=body, **kwargs)


APP = create_app()
PROTECTED = [(m, p) for m, p, _ in routes(APP) if (m, p) not in PUBLIC | PUBLIC_DOCUMENTATION]


def test_the_route_list_equals_what_the_application_mounts():
    listed = [(m, p) for m, p, _ in routes(APP)]
    assert len(listed) == len(set(listed)), "a route was listed twice"
    mounted = {(m.upper(), p) for p, item in APP.openapi()["paths"].items() for m in item}
    hidden = {(m, p) for m, p, r in routes(APP) if not r.include_in_schema}
    assert hidden <= PUBLIC_DOCUMENTATION
    assert set(listed) - hidden == mounted
    assert len(PROTECTED) == len(listed) - len(set(listed) & (PUBLIC | PUBLIC_DOCUMENTATION))


def test_every_mounted_route_names_its_authentication_rule():
    """A new route fails here until it is public by decision or depends on the current user."""
    found = {(m, p): dependency_names(r.dependant) for m, p, r in routes(APP)}
    assert set(found) >= PUBLIC
    for path in (
        "/opportunities/{opportunity_id}",
        "/opportunities/{opportunity_id}/members",
        "/boards/{board_id}/threads",
        "/posts/{post_id}",
    ):
        assert "get_optional_user" in found[("GET", path)]
    for key, names in found.items():
        if key not in PUBLIC | PUBLIC_DOCUMENTATION:
            assert "get_current_user" in names, f"{key} has no authentication dependency"


@pytest.mark.parametrize("path", ["/docs", "/docs/oauth2-redirect"])
def test_public_documentation_is_accessible_without_authentication(path):
    app = create_app()
    with TestClient(app) as client:
        assert client.get(path).status_code == 200
        app.dependency_overrides[authenticate] = lambda: SUSPENDED
        assert client.get(path).status_code == 200


@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_anonymous_requests_get_401_in_the_unified_format(method, path):
    resp = call(TestClient(create_app(opportunity_service=service())), method, path)
    assert resp.status_code == 401
    assert resp.json() == {"error": {"code": "not_authenticated", "message": "Log in to continue."}}


@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_a_suspended_account_gets_403_on_every_protected_route(method, path):
    app = create_app(opportunity_service=service())
    app.dependency_overrides[authenticate] = lambda: SUSPENDED
    resp = call(TestClient(app), method, path)
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "account_suspended"


@pytest.mark.parametrize(("method", "path"), STUDENT_ONLY)
@pytest.mark.parametrize("user", [OWNER, ADMIN], ids=["owner", "admin"])
def test_student_only_routes_refuse_other_roles(method, path, user):
    app = create_app(opportunity_service=service())
    app.dependency_overrides[authenticate] = lambda: user
    resp = call(TestClient(app), method, path)
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "forbidden"


def test_an_unverified_student_cannot_run_the_ai_search():
    app = create_app(opportunity_service=service())
    app.dependency_overrides[authenticate] = lambda: CurrentUser(
        id=uuid4(), role="student", verified=False
    )
    resp = call(TestClient(app), "POST", "/ai-search/runs")
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "not_verified"


@pytest.fixture
def session():
    app = create_app(opportunity_service=service())
    state = {"user": OWNER}
    app.dependency_overrides[authenticate] = lambda: state["user"]
    client = TestClient(app)

    def as_(user):
        state["user"] = user
        return client

    return as_


def valid_body(**extra):
    return {
        "title": "Synthetic research assistant",
        "description": "Synthetic description.",
        "institution_id": str(ITU),
        "deadline": (NOW + timedelta(days=30)).isoformat(),
        "requirements": [{"rule_type": "skill", "threshold": {"skill": "Synthetic"}}],
        **extra,
    }


def make_opportunity(as_, **extra):
    body = valid_body(**extra)
    resp = as_(OWNER).post("/opportunities", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


# Another owner is refused as not the owner; students and admins have the wrong role.
INTRUDERS = [(OTHER_OWNER, "not_owner"), (STUDENT, "forbidden"), (ADMIN, "forbidden")]
INTRUDER_IDS = ["other-owner", "student", "admin"]


@pytest.mark.parametrize("action", ["publish", "close", "reopen", "archive"])
@pytest.mark.parametrize(("intruder", "code"), INTRUDERS, ids=INTRUDER_IDS)
def test_only_the_owner_changes_the_status_of_an_opportunity(session, action, intruder, code):
    created = make_opportunity(session, publish=True)
    resp = session(intruder).post(f"/opportunities/{created['id']}/{action}")
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == code
    assert session(OWNER).get(f"/opportunities/{created['id']}").json()["status"] == "open"


@pytest.mark.parametrize(
    "intruder", [OTHER_OWNER, STUDENT, ADMIN], ids=["other-owner", "student", "admin"]
)
def test_a_draft_is_not_readable_or_listed_for_other_accounts(session, intruder):
    draft = make_opportunity(session)
    assert session(intruder).get(f"/opportunities/{draft['id']}").status_code == 404
    assert session(None).get(f"/opportunities/{draft['id']}").status_code == 404
    assert session(intruder).get("/opportunities/mine").json()["items"] == []


def test_denials_do_not_echo_request_data_or_internals(session):
    created = make_opportunity(session, publish=True)
    resp = session(OTHER_OWNER).patch(
        f"/opportunities/{created['id']}", json={"title": "synthetic-marker-title"}
    )
    text = resp.text
    assert "synthetic-marker-title" not in text and "Traceback" not in text
    assert set(resp.json()) == {"error"}


@pytest.mark.parametrize(("intruder", "code"), INTRUDERS[1:], ids=INTRUDER_IDS[1:])
def test_students_and_admins_cannot_create_or_edit_opportunities(session, intruder, code):
    created = make_opportunity(session, publish=True)
    client = session(intruder)
    created_by_intruder = client.post("/opportunities", json=valid_body())
    assert (created_by_intruder.status_code, created_by_intruder.json()["error"]["code"]) == (
        403,
        code,
    )
    resp = client.patch(f"/opportunities/{created['id']}", json={"title": "Changed"})
    assert (resp.status_code, resp.json()["error"]["code"]) == (403, code)
    assert session(OWNER).get(f"/opportunities/{created['id']}").json()["title"] != "Changed"


def test_another_owner_cannot_edit_an_opportunity(session):
    created = make_opportunity(session, publish=True)
    resp = session(OTHER_OWNER).patch(f"/opportunities/{created['id']}", json={"title": "Changed"})
    assert (resp.status_code, resp.json()["error"]["code"]) == (403, "not_owner")
    assert session(OWNER).get(f"/opportunities/{created['id']}").json()["title"] != "Changed"


def test_an_unverified_owner_cannot_publish_opportunities(session):
    unverified = CurrentUser(id=uuid4(), role="owner", verified=False)
    resp = session(unverified).post("/opportunities", json=valid_body())
    assert (resp.status_code, resp.json()["error"]["code"]) == (403, "not_verified")


# These routes establish or recover credentials rather than requiring an access token.
CREDENTIAL_ROUTES = {
    ("POST", "/auth/registrations"),
    ("POST", "/auth/sessions"),
    ("POST", "/auth/sessions/refresh"),
    ("DELETE", "/auth/sessions/current"),
    ("POST", "/auth/password-resets"),
    ("POST", "/auth/password-resets/complete"),
}


class NoDeliveryMailer:
    async def send(self, to: str, subject: str, text: str) -> None:
        raise AssertionError("Structural authorization tests must not send mail")


@pytest.fixture
def configured_app():
    from secrets import token_bytes

    from app.auth.browser import CookieTransport
    from app.auth.runtime import AuthSettings
    from app.auth.tokens import AccessTokenConfig

    # Inspect composition only: no lifespan, database queries or delivery workers.
    return create_app(
        database_url="postgresql://inventory:inventory@127.0.0.1:1/inventory",
        auth=AuthSettings(
            AccessTokenConfig(token_bytes(32), "inventory", "inventory"),
            CookieTransport("https://synapse.example"),
            reset_delivery_key=token_bytes(32),
        ),
        mailer=NoDeliveryMailer(),
        moderation_enabled=True,
        notification_delivery=True,
        run_profile_workers=False,
    )


def test_configured_runtime_mounts_expected_security_routes(configured_app):
    listed = [(m, p) for m, p, _ in routes(configured_app)]
    assert len(listed) == len(set(listed))
    assert set(listed) >= {(m, p) for m, p, _ in routes(APP)}
    expected = CREDENTIAL_ROUTES | {
        ("GET", "/auth/sessions/me"),
        ("GET", "/admin/users"),
        ("PATCH", "/admin/users/{user_id}/role"),
        ("PATCH", "/admin/users/{user_id}/suspension"),
        ("GET", "/admin/verification-requests"),
        ("PATCH", "/admin/verification-requests/{request_id}"),
        ("GET", "/admin/settings"),
        ("PATCH", "/admin/settings/{key}"),
        ("GET", "/admin/audit-events"),
        ("GET", "/admin/audit-events/{event_id}"),
        ("GET", "/admin/reports"),
        ("GET", "/admin/reports/{report_id}"),
        ("PATCH", "/admin/reports/{report_id}/resolution"),
        ("GET", "/admin/ai-usage"),
        ("GET", "/admin/university-import/runs"),
        ("GET", "/admin/university-import/runs/{run_id}"),
        ("GET", "/notifications"),
        ("GET", "/notifications/unread-count"),
        ("PUT", "/notifications/{notification_id}/read"),
        ("GET", "/notifications/preferences"),
        ("PUT", "/notifications/preferences/{category}"),
        ("PUT", "/notifications/preferences/{category}/email"),
    }
    assert set(listed) >= expected
    mounted = {
        (m.upper(), p) for p, item in configured_app.openapi()["paths"].items() for m in item
    }
    hidden = {(m, p) for m, p, r in routes(configured_app) if not r.include_in_schema}
    assert hidden <= PUBLIC_DOCUMENTATION
    assert set(listed) - hidden == mounted


def test_configured_runtime_protected_routes_require_authentication(configured_app):
    exceptions = PUBLIC | PUBLIC_DOCUMENTATION | CREDENTIAL_ROUTES
    for method, path, route in routes(configured_app):
        if (method, path) not in exceptions:
            assert "get_current_user" in dependency_names(route.dependant), (
                f"{method} {path} has no authentication dependency"
            )


def test_configured_runtime_admin_routes_require_admin_guard(configured_app):
    for method, path, route in routes(configured_app):
        if path.startswith("/admin/"):
            names = dependency_names(route.dependant)
            guard = (
                "require_admin" if path.startswith("/admin/university-import/") else "active_admin"
            )
            assert guard in names, f"{method} {path} has no administrator guard"
