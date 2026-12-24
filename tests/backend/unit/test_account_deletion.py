from contextlib import asynccontextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.auth.browser import CookieTransport
from app.auth.current_user import CurrentUser, authenticate
from app.auth.deletion import (
    AccountDeletion,
    DeletionStore,
    SqlAccountDeletion,
    account_deletion_router,
)
from app.auth.passwords import hash_password
from app.auth.tokens import AccessTokenClaims, AccessTokenConfig, create_access_token
from app.errors import ApiError
from app.main import create_app

NOW = datetime(2026, 1, 1, tzinfo=UTC)
UID = UUID(int=1)
JTI = UUID(int=2)
FILE = UUID(int=3)
ACTOR = CurrentUser(UID, "student", True)
CONFIG = AccessTokenConfig(b"x" * 32, "test", "test")
PASSWORD = "synthetic password"
ORIGIN = "https://synapse.example"
ACCESS = create_access_token(UID, CONFIG, now=NOW, token_id=JTI)


def test_runtime_deletion_is_disabled_and_requires_real_dependencies():
    assert "/auth/account-deletions" not in create_app().openapi()["paths"]
    with pytest.raises(ValueError, match="Account deletion requires PostgreSQL, authentication, mailer, profiles"):
        create_app(account_deletion_enabled=True)


@pytest.mark.parametrize(
    ("actor", "access", "confirmed", "code"),
    [
        (ACTOR, ACCESS, False, "deletion_confirmation_required"),
        (replace(ACTOR, suspended=True), ACCESS, True, "account_suspended"),
        (replace(ACTOR, role="admin"), ACCESS, True, "deletion_blocked"),
        (ACTOR, None, True, "not_authenticated"),
        (ACTOR, "invalid", True, "not_authenticated"),
        (replace(ACTOR, id=FILE), ACCESS, True, "not_authenticated"),
    ],
)
async def test_service_rejects_before_storage(actor, access, confirmed, code):
    store = AsyncMock(spec=DeletionStore)
    with pytest.raises(ApiError) as error:
        await AccountDeletion(store, CONFIG, clock=lambda: NOW).delete(
            actor, access, PASSWORD, confirmed=confirmed
        )
    assert error.value.code == code
    assert not store.mock_calls


async def test_wrong_password_does_not_attempt_erasure(caplog):
    store = AsyncMock(spec=DeletionStore)
    store.password_hash.return_value = hash_password(PASSWORD)
    with pytest.raises(ApiError) as error:
        await AccountDeletion(store, CONFIG, clock=lambda: NOW).delete(
            ACTOR, ACCESS, "incorrect synthetic password", confirmed=True
        )
    assert error.value.code == "invalid_deletion_password"
    assert "synthetic" not in str(error.value) + caplog.text
    store.erase.assert_not_called()


@pytest.mark.parametrize("result", ["deleted", "deletion_in_progress"])
async def test_service_returns_the_store_outcome(result):
    store = AsyncMock(spec=DeletionStore)
    encoded = hash_password(PASSWORD)
    store.password_hash.return_value = encoded
    store.erase.return_value = result
    assert (
        await AccountDeletion(store, CONFIG, clock=lambda: NOW).delete(
            ACTOR, ACCESS, PASSWORD, confirmed=True
        )
        == result
    )
    claims, exact_hash = store.erase.await_args.args
    assert claims.user_id == UID and claims.token_id == JTI and exact_hash == encoded


@pytest.mark.parametrize(
    ("actor", "expected"), [(None, 401), (replace(ACTOR, suspended=True), 403)]
)
def test_http_denies_without_opening_db(actor, expected):
    def no_sessions():
        pytest.fail("Denied request opened a database session")

    app = create_app()
    assert "/auth/account-deletions" not in app.openapi()["paths"]
    app.include_router(
        account_deletion_router(
            no_sessions, CONFIG, CookieTransport(ORIGIN), AsyncMock(), AsyncMock(), AsyncMock()
        )
    )
    app.dependency_overrides[authenticate] = lambda: actor
    with TestClient(app, base_url=ORIGIN) as client:
        response = client.post(
            "/auth/account-deletions", json={"password": PASSWORD, "confirmed": True}
        )
    assert response.status_code == expected


@pytest.mark.parametrize("result", ["deleted", "deletion_in_progress"])
def test_http_returns_a_receipt_and_clears_cookie_only_after_success(monkeypatch, result):
    from app.auth import deletion

    service = AsyncMock()
    service.delete.return_value = result
    monkeypatch.setattr(deletion, "AccountDeletion", lambda *_: service)

    @asynccontextmanager
    async def sessions():
        yield AsyncMock()

    app = create_app()
    app.include_router(
        account_deletion_router(
            sessions, CONFIG, CookieTransport(ORIGIN), AsyncMock(), AsyncMock(), AsyncMock()
        )
    )
    app.dependency_overrides[authenticate] = lambda: ACTOR
    with TestClient(app, base_url=ORIGIN) as client:
        body = {"password": PASSWORD, "confirmed": True}
        rejected = client.post("/auth/account-deletions", json=body)
        assert rejected.status_code == 403 and "set-cookie" not in rejected.headers
        service.delete.assert_not_called()
        response = client.post(
            "/auth/account-deletions",
            json=body,
            headers={
                "Origin": ORIGIN,
                "X-Synapse-Request": "browser",
                "Authorization": f"Bearer {ACCESS}",
            },
        )
    assert response.status_code == (202 if result == "deletion_in_progress" else 201)
    assert response.json() == {"status": result}
    assert response.headers["cache-control"] == "no-store"
    assert "Max-Age=0" in response.headers["set-cookie"]


class TransactionDouble:
    """Simulate the application transaction; PostgreSQL tests verify the real locking/DDL."""

    def __init__(self):
        self.state = dict(
            exists=True,
            revoked=False,
            profile="private",
            post="identifier",
            files=[],
            logged=False,
            notified=False,
        )
        self.order = []
        self.failure = False
        self.dispatching = False
        self.referenced = False
        self.owns_opportunity = False
        self.hash_value = "hash"
        self.in_transaction = False

    @asynccontextmanager
    async def begin(self):
        old = deepcopy(self.state)
        self.in_transaction = True
        try:
            yield
        except BaseException:
            self.state = old
            raise
        finally:
            self.in_transaction = False

    async def execute(self, statement, params=None):
        sql = str(statement)
        if "pg_advisory_xact_lock(411, 22)" in sql:
            self.order.append("membership")
        elif "account_erasure_log" in sql:
            if self.failure:
                raise SQLAlchemyError("private diagnostic")
            assert not {"uid", "email", "password"} & params.keys()
            self.state["logged"] = True
        else:
            pytest.fail("Unexpected write")

    async def scalar(self, statement, _params=None):
        sql = str(statement)
        if "SELECT true FROM users" in sql and "FOR UPDATE" in sql:
            self.order.append("user")
            return self.state["exists"]
        if "clock_timestamp()" in sql:
            return NOW
        if "password_hash" in sql:
            return self.hash_value
        if "admin_audit_events" in sql:
            return self.referenced
        if "opportunities WHERE owner_id=:uid" in sql:
            return self.owns_opportunity
        if "DELETE FROM users" in sql:
            assert self.state["revoked"] and self.state["notified"]
            self.state["exists"] = False
            return True
        pytest.fail("Unexpected read")

    async def scalars(self, statement, _params=None):
        assert "outbox_events" in str(statement) and "FOR UPDATE" in str(statement)
        self.order.append("pending")
        return [self.dispatching]


@pytest.mark.parametrize(
    "scenario",
    [
        "success",
        "rollback",
        "audit",
        "opportunity",
        "dispatch",
        "refresh",
        "suspension",
        "role",
        "password_reset",
        "invalid_object",
    ],
)
async def test_transaction_rechecks_then_erases_or_leaves_everything_unchanged(
    monkeypatch, scenario
):

    db = TransactionDouble()
    initial = deepcopy(db.state)

    async def prepare(_db, uid):
        assert _db is db and db.in_transaction and uid == UID
        db.order.append("module policy")
        db.state.update(profile=None, post="anonymous")
        return ("private/path",) if scenario == "invalid_object" else (FILE, FILE)

    async def confirm(_db, uid):
        assert _db is db and uid == UID and not db.state["revoked"]
        db.state["notified"] = True

    async def enqueue(_db, file):
        assert db.in_transaction and file == FILE
        db.state["files"].append(file)

    async def revoke(_uid, _now):
        db.state["revoked"] = True

    db.failure = scenario == "rollback"
    db.referenced = scenario == "audit"
    db.dispatching = scenario == "dispatch"
    db.owns_opportunity = scenario == "opportunity"
    if scenario == "password_reset":
        db.hash_value = "changed under the user lock"
    store = SqlAccountDeletion(db, prepare, confirm, enqueue)
    store.auth.revoke_account_credentials = revoke
    live = (
        None
        if scenario == "refresh"
        else (
            replace(
                ACTOR,
                suspended=scenario == "suspension",
                role={"role": "admin", "opportunity": "owner"}.get(scenario, "student"),
            ),
            NOW,
        )
    )
    store.auth.identity = AsyncMock(return_value=live)
    if scenario == "success":
        assert (
            await store.erase(AccessTokenClaims(UID, JTI, NOW, NOW.replace(year=2027)), "hash")
            == "deletion_in_progress"
        )
        assert db.order == ["membership", "user", "pending", "module policy"]
        assert db.state == dict(
            exists=False,
            revoked=True,
            profile=None,
            post="anonymous",
            files=[FILE],
            logged=True,
            notified=True,
        )
    else:
        with pytest.raises(ApiError) as error:
            await store.erase(AccessTokenClaims(UID, JTI, NOW, NOW.replace(year=2027)), "hash")
        if scenario in {"audit", "opportunity"}:
            assert error.value.status == 409
            assert error.value.code == (
                "owner_has_opportunities" if scenario == "opportunity" else "deletion_blocked"
            )
            assert "module policy" not in db.order
        assert db.order[:2] == ["membership", "user"] and db.state == initial
        assert "private diagnostic" not in str(error.value) and error.value.__context__ is None
