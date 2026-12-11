from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app import main
from app.admin.service import SettingsReader
from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app
from app.runtime import RuntimeConfig

ENV = {
    "SYNAPSEITU_RUNTIME": "enabled",
    "DATABASE_URL": "postgresql://user:secret@127.0.0.1/synthetic",
    "SYNAPSEITU_ACCESS_KEY": "ab" * 32,
    "SYNAPSEITU_RECOVERY_KEY": "cd" * 32,
    "SYNAPSEITU_TOKEN_ISSUER": "synapse",
    "SYNAPSEITU_TOKEN_AUDIENCE": "synapse-web",
    "SYNAPSEITU_PUBLIC_ORIGIN": "https://synapse.example",
}
STUDENT = CurrentUser(UUID(int=7), "student", True)
ADMIN = CurrentUser(UUID(int=8), "admin", True)


@pytest.fixture
def engine(monkeypatch):
    fake = SimpleNamespace(dispose=AsyncMock())
    create = []

    def make(url):
        create.append(url)
        return fake

    monkeypatch.setattr(main, "create_engine", make)
    fake.created = create
    return fake


def paths(app):
    return set(app.openapi()["paths"])


def test_the_runtime_is_off_unless_explicitly_enabled():
    for env in ({}, {"DATABASE_URL": "x"}, ENV | {"SYNAPSEITU_RUNTIME": "1"}):
        assert RuntimeConfig.from_env(env) is None


@pytest.mark.parametrize(
    "change",
    [
        {"DATABASE_URL": ""},
        {"SYNAPSEITU_ACCESS_KEY": "short"},
        {"SYNAPSEITU_RECOVERY_KEY": "ab" * 32},
        {"SYNAPSEITU_TOKEN_ISSUER": ""},
        {"SYNAPSEITU_TOKEN_AUDIENCE": "has space"},
        {"SYNAPSEITU_PUBLIC_ORIGIN": "http://synapse.example"},
        {"SYNAPSEITU_PUBLIC_ORIGIN": ""},
        {"SYNAPSEITU_LOCAL_DEVELOPMENT": "yes"},
    ],
)
def test_an_enabled_but_invalid_profile_fails_closed(change):
    with pytest.raises(ValueError):
        RuntimeConfig.from_env(ENV | change)


def test_secrets_are_not_in_the_representation():
    text = repr(RuntimeConfig.from_env(ENV))
    for secret in ("secret", "ab" * 32, "cd" * 32):
        assert secret not in text


def test_unconfigured_apps_mount_none_of_the_runtime_modules(engine):
    for app in (create_app(), create_app(database_url=ENV["DATABASE_URL"])):
        found = paths(app)
        assert not any(p.startswith(("/auth", "/admin", "/notifications")) for p in found)
        assert "/opportunities" in found and "/ai-search/runs" in found
        assert getattr(app.state, "ai_search_switch", None) is None


def test_the_configured_runtime_mounts_only_the_agreed_modules(engine):
    app = create_app(runtime=RuntimeConfig.from_env(ENV))
    found = paths(app)
    for expected in (
        "/auth/sessions",
        "/auth/sessions/me",
        "/auth/registrations",
        "/auth/password-resets",
        "/auth/password-resets/complete",
        "/admin/settings",
        "/admin/reports",
        "/notifications",
        "/opportunities",
        "/eligibility/opportunities",
        "/ai-search/runs",
    ):
        assert expected in found
    assert not any("account-deletions" in p for p in found)  # Deletion stays unmounted.
    assert not any(p.startswith("/admin/ai-usage") or "import" in p for p in found)
    assert isinstance(app.state.ai_search_switch, SettingsReader)
    assert app.state.auth_service_factory is not None
    assert engine.created == [ENV["DATABASE_URL"]]  # One shared engine for every module.


def test_the_runtime_owns_its_configuration_and_validates_before_opening_resources(engine):
    runtime = RuntimeConfig.from_env(ENV)
    for kwargs in ({"database_url": "postgresql://x/y"}, {"auth_config": runtime.tokens}):
        with pytest.raises(ValueError):
            create_app(runtime=runtime, **kwargs)
    assert engine.created == []


def test_authentication_and_authorization_guard_the_mounted_routes(engine):
    app = create_app(runtime=RuntimeConfig.from_env(ENV))
    with TestClient(app) as client:
        assert client.get("/admin/settings").status_code == 401
        assert client.get("/notifications").status_code == 401
        app.dependency_overrides[authenticate] = lambda: STUDENT
        assert client.get("/admin/settings").status_code == 403
        app.dependency_overrides[authenticate] = lambda: replace_suspended(ADMIN)
        assert client.get("/admin/settings").status_code == 403


def replace_suspended(user):
    return CurrentUser(user.id, user.role, user.verified, True)


def test_browser_writes_require_the_configured_same_origin(engine):
    app = create_app(runtime=RuntimeConfig.from_env(ENV))
    with TestClient(app) as client:
        response = client.post(
            "/auth/registrations",
            json={"name": "S", "email": "s@example.edu", "password": "x" * 12, "role": "student"},
            headers={"Origin": "https://evil.example"},
        )
    assert response.status_code == 403


def test_the_switch_is_authoritative_for_ai_search(engine):
    app = create_app(runtime=RuntimeConfig.from_env(ENV))
    settings = SimpleNamespace(value=False)

    async def read_settings(keys):
        return {key: settings.value for key in keys}

    app.state.ai_search_switch = SettingsReader(SimpleNamespace(read_settings=read_settings))
    app.dependency_overrides[authenticate] = lambda: STUDENT
    with TestClient(app) as client:
        body = {"key": str(UUID(int=1))}
        assert client.post("/ai-search/runs", json=body).json()["outcome"] == "switch_off"
        settings.value = True  # No service is composed: an enabled switch still fails closed.
        response = client.post("/ai-search/runs", json=body)
        assert response.status_code == 503 and response.json()["error"]["code"] == "not_configured"


def test_the_engine_is_disposed_on_shutdown_and_when_the_body_raises(engine):
    with TestClient(create_app(runtime=RuntimeConfig.from_env(ENV))):
        pass
    engine.dispose.assert_awaited_once()
    with (
        pytest.raises(RuntimeError),
        TestClient(create_app(runtime=RuntimeConfig.from_env(ENV))),
    ):
        raise RuntimeError("request handling failed")
    assert engine.dispose.await_count == 2
