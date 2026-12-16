import asyncio
import threading
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth import lifecycle
from app.auth.api import session_router
from app.auth.current_user import CurrentUser
from app.auth.hash_work import run_hash_work
from app.auth.lifecycle import AuthService, Credential, RefreshState, SessionPolicy
from app.auth.passwords import hash_password
from app.auth.tokens import AccessTokenConfig, create_access_token
from app.errors import ApiError
from app.main import create_app

START = datetime(2026, 12, 6, tzinfo=UTC)
PASSWORD = " synthetic login password "
CONFIG = AccessTokenConfig(b"x" * 32, "test", "test-api")


class Store:
    """Service double. PostgreSQL locking and rollback have separate integration tests."""

    def __init__(self):
        self.user = CurrentUser(uuid4(), "student", False)
        self.stored = hash_password(PASSWORD)
        self.sessions = {}
        self.tokens = {}
        self.commits = 0

    @asynccontextmanager
    async def transaction(self):
        yield
        self.commits += 1

    async def credentials(self, email):
        if email == "a@example.edu":
            return Credential(self.user.id, self.stored)

    async def lock_account(self, user_id, email):
        return self.user, self.stored

    async def open_session(self, user_id, session_id, jti, expiry, digest):
        self.sessions[session_id] = [jti, expiry, False]
        self.tokens[digest] = (session_id, False)

    async def lock_refresh(self, digest):
        if digest in self.tokens:
            sid, used = self.tokens[digest]
            _, expiry, revoked = self.sessions[sid]
            return RefreshState(sid, self.user, expiry, expiry, used, revoked)

    async def rotate(self, state, old, new, jti, now):
        self.tokens[old] = (state.session_id, True)
        self.tokens[new] = (state.session_id, False)
        self.sessions[state.session_id][0] = jti

    async def revoke(self, session_id, now):
        self.sessions[session_id][2] = True

    async def identity(self, claims, now):
        for jti, expiry, revoked in self.sessions.values():
            if (
                self.user.id == claims.user_id
                and claims.token_id == jti
                and now < expiry
                and not revoked
            ):
                return self.user, expiry

    async def revoke_all(self, user_id, now):
        for row in self.sessions.values():
            row[2] = True


@pytest.fixture
def setup():
    store = Store()
    clock = [START]
    return store, AuthService(store, CONFIG, clock=lambda: clock[0]), clock


async def login(service):
    return await service.login(" A@Example.edu ", PASSWORD)


async def test_login_identity_is_authoritative_and_access_expires(setup):
    store, service, clock = setup
    pair = await login(service)
    assert pair.access_token not in repr(pair) and pair.refresh_token not in repr(pair)
    assert pair.refresh_token not in store.tokens
    assert await service.resolve(pair.access_token) == store.user
    store.user = replace(store.user, role="owner", verified=True)
    assert await service.resolve(pair.access_token) == store.user
    store.user = replace(store.user, suspended=True)
    assert (await service.resolve(pair.access_token)).suspended
    clock[0] += timedelta(minutes=15)
    with pytest.raises(ApiError, match="Log in"):
        await service.resolve(pair.access_token)


async def test_unknown_and_wrong_password_do_one_check_and_share_error(setup, monkeypatch, caplog):
    store, service, _ = setup
    calls = []
    original = lifecycle.verify_password

    def verify(password, encoded):
        calls.append(encoded.startswith("$argon2id$"))
        return original(password, encoded)

    monkeypatch.setattr(lifecycle, "verify_password", verify)
    for email in ("a@example.edu", "unknown@example.edu"):
        with pytest.raises(ApiError) as e:
            await service.login(email, "private invalid password")
        assert (e.value.status, e.value.code) == (401, "invalid_credentials")
        assert email not in str(e.value) + caplog.text
        assert "private invalid password" not in str(e.value) + caplog.text
    assert calls == [True, True]
    assert not store.sessions


async def test_suspension_only_disclosed_after_valid_password(setup):
    store, service, _ = setup
    store.user = replace(store.user, suspended=True)
    for password, status in [("bad", 401), (PASSWORD, 403)]:
        with pytest.raises(ApiError) as e:
            await service.login("a@example.edu", password)
        assert e.value.status == status
    assert not store.sessions


async def test_refresh_after_suspension_revokes_the_session(setup):
    store, service, _ = setup
    first = await login(service)
    store.user = replace(store.user, suspended=True)
    with pytest.raises(ApiError):
        await service.refresh(first.refresh_token)
    store.user = replace(store.user, suspended=False)
    with pytest.raises(ApiError):
        await service.resolve(first.access_token)


async def test_unavailable_auth_store_returns_a_private_error():
    from app.auth.storage import SqlAuthRepository

    class Unavailable:
        @asynccontextmanager
        async def begin(self):
            raise ConnectionError("private database address")
            yield

    service = AuthService(SqlAuthRepository(Unavailable()), CONFIG)
    with pytest.raises(ApiError) as e:
        await login(service)
    assert e.value.status == 503 and "private database address" not in str(e.value)
    assert e.value.__context__ is None


async def test_replay_commits_revocation_before_denial(setup):
    store, service, _ = setup
    first = await login(service)
    second = await service.refresh(first.refresh_token)
    assert first.refresh_token != second.refresh_token
    assert await service.resolve(second.access_token) == store.user
    with pytest.raises(ApiError):
        await service.resolve(first.access_token)
    before = store.commits
    with pytest.raises(ApiError):
        await service.refresh(first.refresh_token)
    assert store.commits == before + 1
    with pytest.raises(ApiError):
        await service.resolve(second.access_token)
    with pytest.raises(ApiError):
        await service.refresh(second.refresh_token)


async def test_absolute_expiry_cannot_slide(setup):
    _, service, clock = setup
    first = await login(service)
    clock[0] += timedelta(days=7, seconds=-1)
    last = await service.refresh(first.refresh_token)
    clock[0] += timedelta(seconds=1)
    with pytest.raises(ApiError):
        await service.refresh(last.refresh_token)
    with pytest.raises(ApiError):
        await service.resolve(last.access_token)


@pytest.mark.parametrize("all_sessions", [False, True])
async def test_logout_scope_is_explicit(setup, all_sessions):
    store, _, clock = setup
    service = AuthService(
        store, CONFIG, policy=SessionPolicy(logout_all=all_sessions), clock=lambda: clock[0]
    )
    a, b = await login(service), await login(service)
    await service.logout(a.refresh_token)
    with pytest.raises(ApiError):
        await service.refresh(a.refresh_token)
    if all_sessions:
        with pytest.raises(ApiError):
            await service.resolve(b.access_token)
    else:
        assert await service.resolve(b.access_token) == store.user


async def test_cancelling_caller_does_not_free_hash_capacity():
    gate = threading.Event()
    starts = [threading.Event(), threading.Event()]

    def work(start):
        start.set()
        gate.wait(5)

    tasks = [asyncio.create_task(run_hash_work(work, start)) for start in starts]
    try:
        for start in starts:
            assert await asyncio.to_thread(start.wait, 2)
        tasks[0].cancel()
        with pytest.raises(asyncio.CancelledError):
            await tasks[0]
        with pytest.raises(ApiError) as e:
            await run_hash_work(str, "excess")
        assert e.value.status == 503
    finally:
        gate.set()
        await asyncio.gather(*tasks, return_exceptions=True)


def test_missing_configuration_and_public_routes():
    with TestClient(create_app()) as client:
        assert client.get("/opportunities/mine").status_code == 401
        response = client.get("/opportunities/mine", headers={"Authorization": "Bearer synthetic"})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "not_configured"
        auth_delivery_paths = {
            "/auth/registrations",
            "/auth/password-resets",
            "/auth/password-resets/complete",
            "/auth/sessions",
            "/auth/sessions/me",
            "/auth/sessions/refresh",
            "/auth/sessions/current",
        }
        mounted_paths = set(client.get("/openapi.json").json()["paths"])
        assert auth_delivery_paths.isdisjoint(mounted_paths)


async def test_wrong_subject_cannot_use_another_users_session(setup):
    store, service, _ = setup
    await login(service)
    ((jti, _, _),) = store.sessions.values()
    mismatch = create_access_token(uuid4(), CONFIG, now=START, token_id=jti)
    with pytest.raises(ApiError):
        await service.resolve(mismatch)


async def test_changed_hash_between_login_and_lock_cannot_open_session(setup, monkeypatch):
    store, service, _ = setup

    async def changed(user_id, email):
        return store.user, hash_password("changed synthetic password")

    monkeypatch.setattr(store, "lock_account", changed)
    with pytest.raises(ApiError) as e:
        await login(service)
    assert e.value.code == "invalid_credentials"
    assert not store.sessions


async def test_logout_after_access_expiry_and_stale_logout_is_family_scoped(setup):
    store, service, clock = setup
    first, other = await login(service), await login(service)
    successor = await service.refresh(first.refresh_token)
    with pytest.raises(ApiError):
        await service.logout(first.refresh_token)
    with pytest.raises(ApiError):
        await service.resolve(successor.access_token)
    assert await service.resolve(other.access_token) == store.user
    clock[0] += timedelta(minutes=15)
    await service.logout(other.refresh_token)
    with pytest.raises(ApiError):
        await service.refresh(other.refresh_token)


def test_isolated_http_lifecycle_and_shared_guards(setup, caplog):
    from typing import Annotated

    from fastapi import Depends

    from app.auth.current_user import get_current_user, get_optional_user

    store, service, _ = setup

    class Transport:
        # Test fixture holds one client's refresh credential outside HTTP responses.
        token = ""

        def check_request(self, request):
            if request.headers.get("origin") != "https://test.example":
                raise ApiError(403, "forbidden", "Request denied.")

        def set_refresh(self, response, token):
            self.token = token

        def refresh_credential(self, request):
            return self.token

        def optional_refresh_credential(self, request):
            return self.token or None

        def clear_refresh(self, response):
            self.token = ""

    @asynccontextmanager
    async def factory():
        yield service

    transport = Transport()
    app = create_app()
    app.state.auth_service_factory = factory
    app.include_router(session_router(transport))

    @app.get("/private")
    def private(user: Annotated[CurrentUser, Depends(get_current_user)]):
        return {"role": user.role, "verified": user.verified}

    @app.get("/optional")
    def optional(user: Annotated[CurrentUser | None, Depends(get_optional_user)]):
        return {"signed_in": user is not None}

    with TestClient(app) as client:
        data = {"email": "a@example.edu", "password": PASSWORD}
        path = "/auth/sessions"
        headers = {"origin": "https://test.example"}
        invalid = client.post(path, json={**data, PASSWORD: "unexpected"}, headers=headers)
        assert invalid.status_code == 422
        assert PASSWORD not in invalid.text
        assert client.post(path, json=data).status_code == 403
        assert not store.sessions
        response = client.post(path, json=data, headers=headers)
        assert response.status_code == 201 and response.headers["cache-control"] == "no-store"
        first = response.json()["access_token"]
        headers["x-synapse-session"] = response.json()["session_id"]
        assert transport.token and transport.token not in response.text

        def bearer(token):
            return {"authorization": "Bearer " + token}

        assert client.get("/private", headers=bearer(first)).json() == {
            "role": "student",
            "verified": False,
        }
        assert client.get("/optional").json() == {"signed_in": False}
        assert (
            client.get("/optional", headers={"authorization": "Basic private"}).status_code == 401
        )
        refreshed = client.post(path + "/refresh", headers=headers)
        assert refreshed.status_code == 200
        second = refreshed.json()["access_token"]
        assert client.get("/private", headers=bearer(first)).status_code == 401
        store.user = replace(store.user, role="admin", verified=True)
        assert client.get("/private", headers=bearer(second)).json() == {
            "role": "admin",
            "verified": True,
        }
        store.user = replace(store.user, suspended=True)
        assert client.get("/private", headers=bearer(second)).status_code == 403
        assert client.get("/optional", headers=bearer(second)).json() == {"signed_in": False}
        assert client.delete(path + "/current", headers=headers).status_code == 204
        assert transport.token == ""
        assert client.get("/private", headers=bearer(second)).status_code == 401
        assert all(value not in caplog.text for value in [first, second, PASSWORD, data["email"]])


async def test_university_import_runs_checks_live_admin_identity(setup):
    from unittest.mock import AsyncMock

    from httpx import ASGITransport, AsyncClient

    from app.auth.current_user import get_current_user
    from app.auth.tokens import validate_access_token

    try:
        from app.university_import.admin_api import create_admin_import_router
    except ModuleNotFoundError as error:
        if error.name != "app.university_import":
            raise
        pytest.skip("Requires the actual university import router from PR #63")

    store, service, clock = setup
    store.user = replace(store.user, role="admin", verified=True)
    pair = await login(service)
    connection = AsyncMock()
    connection.fetch.return_value = []

    async def get_connection():
        return connection

    @asynccontextmanager
    async def factory():
        yield service

    app = create_app()
    app.state.auth_service_factory = factory
    app.include_router(create_admin_import_router(get_current_user, get_connection))
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="https://test.example",
        headers={"Authorization": "Bearer " + pair.access_token},
    ) as client:
        path = "/admin/university-import/runs"
        response = await client.get(path)
        assert response.status_code == 200 and response.json() == []
        store.user = replace(store.user, suspended=True)
        assert (await client.get(path)).status_code == 403
        store.user = replace(store.user, suspended=False, role="student")
        assert (await client.get(path)).status_code == 403
        store.user = replace(store.user, role="admin")
        await service.logout(pair.refresh_token)
        assert (await client.get(path)).status_code == 401
        assert validate_access_token(pair.access_token, CONFIG, now=clock[0]).expires_at > clock[0]
        connection.fetch.assert_awaited_once()


async def test_browser_switch_retires_one_family_and_rejects_stale_tab(setup):
    _, service, _ = setup
    original, other_device = await login(service), await login(service)
    await service.retire_browser_session(original.refresh_token)
    replacement = await login(service)
    with pytest.raises(ApiError):
        await service.resolve(original.access_token)
    with pytest.raises(ApiError):
        await service.refresh(original.refresh_token)
    for operation in (service.refresh, service.logout):
        with pytest.raises(ApiError) as e:
            await operation(replacement.refresh_token, expected_session=original.session_id)
        assert e.value.status == 409
    await service.resolve(other_device.access_token)
    rotated = await service.refresh(
        replacement.refresh_token, expected_session=replacement.session_id
    )
    assert rotated.session_id == replacement.session_id
