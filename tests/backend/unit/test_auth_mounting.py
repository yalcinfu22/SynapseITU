"""The session routes in the running application (WBS-1.1; Search Path).

The routes, the service and the browser transport are those of the authentication module.
This file tests only how ``create_app`` mounts them: from explicit settings, never by default.
"""

import pytest
from fastapi.testclient import TestClient

from app.auth.runtime import AuthSettings, mailer_from_env
from app.main import create_app

UI = "http://localhost:3000"
DATABASE = "postgresql://user:password@127.0.0.1:1/none"  # never connected in these tests
KEY = "k" * 32
ENV = {
    "AUTH_SIGNING_KEY": KEY,
    "AUTH_ISSUER": "synapseitu",
    "AUTH_AUDIENCE": "synapseitu-api",
    "AUTH_BROWSER_ORIGIN": UI,
    "AUTH_LOCAL_DEVELOPMENT": "true",
}
SESSION_PATHS = {
    "/auth/sessions",
    "/auth/sessions/me",
    "/auth/sessions/refresh",
    "/auth/sessions/current",
}


class Outgoing:
    async def send(self, to: str, subject: str, text: str) -> None: ...


def paths(app) -> set[str]:
    return {path for path in app.openapi()["paths"] if path.startswith("/auth/")}


def test_no_settings_means_no_session_route_and_no_default_key():
    assert AuthSettings.from_env({}) is None
    assert AuthSettings.from_env({**ENV, "AUTH_SIGNING_KEY": ""}) is None

    for app in (create_app(), create_app(database_url=DATABASE)):
        assert not paths(app) & SESSION_PATHS
        assert getattr(app.state, "auth_service_factory", None) is None


def test_settings_that_are_not_complete_or_not_safe_stop_the_start():
    for broken in (
        {**ENV, "AUTH_SIGNING_KEY": "short"},
        {key: value for key, value in ENV.items() if key != "AUTH_BROWSER_ORIGIN"},
        {**ENV, "AUTH_LOCAL_DEVELOPMENT": "false"},  # an http origin needs the local switch
        {**ENV, "AUTH_LOCAL_DEVELOPMENT": "yes"},
    ):
        with pytest.raises(ValueError):
            AuthSettings.from_env(broken)


def test_with_settings_and_a_database_the_session_routes_are_mounted():
    app = create_app(database_url=DATABASE, auth=AuthSettings.from_env(ENV), mailer=Outgoing())

    assert paths(app) >= SESSION_PATHS
    assert app.state.auth_service_factory is not None
    # Registration writes its verification job to the outbox of the same database.
    assert "/auth/registrations" in paths(app)
    # Password reset needs its own explicit delivery key.
    assert not any(path.startswith("/auth/password-resets") for path in paths(app))
    # Settings with no database cannot serve a login.
    with pytest.raises(ValueError):
        create_app(auth=AuthSettings.from_env(ENV))


def preflight(app, origin: str = UI):
    client = TestClient(app, base_url="http://localhost:8000")
    return client.options(
        "/eligibility/opportunities",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization,x-synapse-request",
        },
    )


def test_cors_is_on_only_for_the_local_development_origin():
    local = create_app(database_url=DATABASE, auth=AuthSettings.from_env(ENV))
    assert preflight(local).headers["access-control-allow-origin"] == UI
    assert "access-control-allow-origin" not in preflight(local, "http://localhost:3001").headers

    https = {
        **ENV,
        "AUTH_BROWSER_ORIGIN": "https://synapse.example",
        "AUTH_LOCAL_DEVELOPMENT": "false",
    }
    production = create_app(database_url=DATABASE, auth=AuthSettings.from_env(https))
    assert (
        "access-control-allow-origin"
        not in preflight(production, "https://synapse.example").headers
    )
    assert "access-control-allow-origin" not in preflight(create_app()).headers


def test_with_no_mailer_an_account_cannot_be_made_and_login_still_works():
    app = create_app(database_url=DATABASE, auth=AuthSettings.from_env(ENV))
    assert "/auth/registrations" not in paths(app) and paths(app) >= SESSION_PATHS
    assert mailer_from_env({}) is None
    assert mailer_from_env({"SMTP_HOST": "mailpit", "SMTP_PORT": "1025"}) is not None


def test_password_reset_needs_a_separate_key_and_a_mailer():
    reset_paths = {"/auth/password-resets", "/auth/password-resets/complete"}
    for key in ("short", KEY):
        with pytest.raises(ValueError):
            AuthSettings.from_env({**ENV, "AUTH_RESET_DELIVERY_KEY": key})
    auth = AuthSettings.from_env({**ENV, "AUTH_RESET_DELIVERY_KEY": "r" * 32})
    assert "r" * 32 not in repr(auth)
    assert not (paths(create_app(database_url=DATABASE, auth=auth)) & reset_paths)
    app = create_app(database_url=DATABASE, auth=auth, mailer=Outgoing())
    assert reset_paths <= paths(app)
    assert app.state.reset_delivery_worker is not None


async def test_password_reset_email_uses_a_fragment():
    from app.auth.recovery import ResetDelivery
    from app.auth.reset_delivery import send_reset_mail

    class Capture:
        async def send(self, to: str, subject: str, text: str) -> None:
            assert to == "student@example.edu"
            assert "password reset" in subject
            assert "https://synapse.example/reset-password#token=" + "x" * 43 in text
            assert "?token=" not in text

    await send_reset_mail(
        Capture(), "https://synapse.example", ResetDelivery("student@example.edu", "x" * 43)
    )
