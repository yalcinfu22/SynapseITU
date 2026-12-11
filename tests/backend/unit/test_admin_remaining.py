from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.admin.ai_usage import report_usage
from app.admin.api import create_admin_router
from app.admin.manual_verification import FailedDelivery, ManualVerification, PendingReview
from app.admin.service import SettingsReader
from app.ai_search.ranking import Ranker
from app.ai_search.service import AISearchService, Outcome, Result
from app.auth.current_user import CurrentUser, authenticate
from app.auth.tokens import AccessTokenConfig, create_access_token, validate_access_token
from app.errors import ApiError
from app.main import create_app

ADMIN = CurrentUser(UUID(int=81), "admin", True)
STUDENT = CurrentUser(UUID(int=82), "student", True)
NOW = datetime.now(UTC)
MONTH = NOW.date().replace(day=1)
ITEM = PendingReview(UUID(int=83), STUDENT.id, NOW)
CONFIG = AccessTokenConfig(b"A" * 32, "admin-review", "synapseitu")
TOKEN = create_access_token(ADMIN.id, CONFIG, now=NOW)
CLAIMS = validate_access_token(TOKEN, CONFIG, now=NOW)
VERIFY = "/admin/verification-requests"


def app_with(actor, sessions, queue=None):
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: actor
    app.include_router(create_admin_router(sessions, operations=CONFIG, verification_queue=queue))
    return app


def never_open():
    pytest.fail("Request must not open a DB session")


@pytest.mark.parametrize(
    ("actor", "expected"),
    [(None, 401), (STUDENT, 403), (CurrentUser(ADMIN.id, "admin", True, True), 403)],
)
def test_operations_deny_unauthorized_requests_before_storage(actor, expected):
    with TestClient(app_with(actor, never_open)) as client:
        for path in ("/admin/ai-usage", VERIFY, f"{VERIFY}/{ITEM.id}"):
            assert client.get(path).status_code == expected
        assert (
            client.patch(
                f"{VERIFY}/{ITEM.id}", json={"decision": "approve", "confirmed": True}
            ).status_code
            == expected
        )


def test_unconfigured_sources_fail_closed_and_do_not_report_zero():
    with TestClient(app_with(ADMIN, never_open)) as client:
        response = client.get("/admin/ai-usage")
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {
            "month": str(MONTH),
            "reservations": None,
            "allowance": None,
            "cv_runs_all_time": None,
            "cv_credits_charged": None,
            "provider_tokens": None,
        }
        assert client.get("/admin/ai-usage", params={"month": "2026-01-03"}).status_code == 422
        assert client.get(VERIFY).status_code == 503
        path = f"{VERIFY}/{ITEM.id}"
        headers = {"Authorization": f"Bearer {TOKEN}"}
        assert (
            client.patch(
                path, headers=headers, json={"decision": "approve", "confirmed": "true"}
            ).status_code
            == 422
        )
        assert (
            client.patch(path, json={"decision": "approve", "confirmed": True}).status_code == 401
        )
        assert (
            client.patch(
                path, headers=headers, json={"decision": "approve", "confirmed": True}
            ).status_code
            == 503
        )
        assert client.post("/admin/ai-usage", json={}).status_code == 405
    assert "/admin/ai-usage" not in create_app().openapi()["paths"]


class Rows:
    def __init__(self, values):
        self.values = values

    def mappings(self):
        return self

    def one(self):
        return self.values[0]

    def all(self):
        return self.values


class UsageDatabase:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    @asynccontextmanager
    async def begin(self):
        yield

    async def execute(self, statement, args=None):
        sql = str(statement)
        self.calls.append((sql, args))
        if self.fail:
            raise SQLAlchemyError("synthetic private values")
        if "FROM ai_monthly_usage" in sql:
            return Rows([{"used": 7, "reserved": 3}])
        if "FROM ai_allowance_reservations" in sql:
            return Rows([{"feature": "ai_search", "settled": 5, "reserved": 3, "released": 2}])
        if "FROM credit_cv_runs" in sql:
            return Rows([{"reserved": 1, "succeeded": 3, "failed": 2}])
        return None

    async def scalar(self, statement, args):
        self.calls.append((str(statement), args))
        assert "cv_charge" in str(statement)
        return 20


async def test_usage_keeps_allowance_run_and_credit_metrics_distinct():
    db = UsageDatabase()
    usage = await report_usage(db, MONTH)
    assert "REPEATABLE READ READ ONLY" in db.calls[0][0]
    assert "statement_timeout" in db.calls[1][0]
    assert all(params == {"month": MONTH} for query, params in db.calls if ":month" in query)
    assert usage.allowance.used == 7
    assert usage.reservations[0].settled == 5
    assert usage.cv_runs_all_time.succeeded == 3 and usage.cv_credits_charged == 20
    assert usage.provider_tokens is None


async def test_usage_failure_is_sanitized(caplog):
    with pytest.raises(ApiError) as failure:
        await report_usage(UsageDatabase(fail=True), MONTH)
    assert failure.value.code == "ai_usage_unavailable"
    assert failure.value.__context__ is None and "private values" not in caplog.text


class DecisionDatabase:
    def __init__(self):
        self.change = []
        self.domain = UUID(int=84)
        self.role = "student"
        self.tx = False

    @asynccontextmanager
    async def begin(self):
        self.tx = True
        try:
            yield
        except Exception:
            self.change.clear()
            raise
        finally:
            self.tx = False

    async def execute(self, statement, args=None):
        assert self.tx and "pg_advisory_xact_lock(411, 22)" in str(statement)
        self.change.append("lock")

    async def scalar(self, statement, args=None):
        sql = str(statement)
        assert self.tx
        if "institution_domains" in sql:
            assert args == {"domain": "institution.test"}
            return self.domain
        if "clock_timestamp()" in sql:
            return NOW
        if "SELECT role" in sql:
            assert args == {"id": STUDENT.id}
            return self.role
        if "UPDATE users SET verified_at" in sql:
            self.change.append(("verify", args["institution"]))
            return True
        raise AssertionError(sql)


class Queue:
    def __init__(self, db):
        self.db = db
        self.pending = ITEM
        self.evidence = FailedDelivery(ITEM, "synthetic@institution.test", 4, "delivery_exhausted")

    async def find_pending(self, db, request_id):
        assert db is self.db and request_id == ITEM.id
        return self.pending

    async def lock_failed_delivery(self, db, request_id):
        assert db.tx
        return self.evidence

    async def record_decision(self, db, request_id, decision, occurred_at):
        assert db.tx and occurred_at == NOW
        db.change.append(("decision", decision))
        return True


@pytest.fixture
def decision_store(monkeypatch):
    db = DecisionDatabase()
    queue = Queue(db)

    async def audit(self, event):
        assert self.db.tx and event.admin_id == ADMIN.id and event.target_ref == str(ITEM.id)
        self.db.change.append(("audit", event.action))

    monkeypatch.setattr(
        "app.admin.manual_verification.VerificationStore.pending_recipient",
        AsyncMock(return_value="synthetic@institution.test"),
    )
    monkeypatch.setattr(
        "app.admin.manual_verification.SqlAuthRepository.identity",
        AsyncMock(return_value=(ADMIN, CLAIMS.expires_at)),
    )
    monkeypatch.setattr(ManualVerification, "_lock_active_admin", AsyncMock(return_value=True))
    monkeypatch.setattr(ManualVerification, "_append", audit)
    return db, queue, ManualVerification(db, queue)


@pytest.mark.parametrize("decision", ["approve", "deny"])
async def test_manual_decision_changes_only_eligible_records_and_audits(decision_store, decision):
    db, _, store = decision_store
    await store.resolve(ADMIN, CLAIMS, ITEM.id, decision)
    expected = ["lock", ("decision", decision)]
    if decision == "approve":
        expected.append(("verify", db.domain))
    assert db.change == [*expected, ("audit", f"verification.{decision}")]


@pytest.mark.parametrize(
    "blocked", ["domain", "mailbox", "attempts", "uncertain", "already_closed", "role", "revoked"]
)
async def test_manual_decision_rejects_stale_or_ineligible_request(
    decision_store, blocked, monkeypatch
):
    db, queue, store = decision_store
    if blocked == "domain":
        db.domain = None
    elif blocked == "role":
        db.role = "admin"
    elif blocked == "mailbox":
        queue.evidence = FailedDelivery(ITEM, "old@institution.test", 4, "delivery_exhausted")
    elif blocked == "attempts":
        queue.evidence = FailedDelivery(ITEM, "synthetic@institution.test", 2, "delivery_exhausted")
    elif blocked == "uncertain":
        queue.evidence = FailedDelivery(ITEM, "synthetic@institution.test", 4, "uncertain")
    elif blocked == "revoked":
        monkeypatch.setattr(
            "app.admin.manual_verification.SqlAuthRepository.identity", AsyncMock(return_value=None)
        )
    else:
        queue.pending = None
    with pytest.raises(ApiError) as conflict:
        await store.resolve(ADMIN, CLAIMS, ITEM.id, "approve")
    assert conflict.value.status == (401 if blocked == "revoked" else 409)
    assert not db.change


async def test_manual_audit_failure_rolls_back_request_and_verification(
    decision_store, monkeypatch
):
    db, _, store = decision_store
    monkeypatch.setattr(
        ManualVerification, "_append", AsyncMock(side_effect=SQLAlchemyError("internal"))
    )
    with pytest.raises(ApiError) as failure:
        await store.resolve(ADMIN, CLAIMS, ITEM.id, "approve")
    assert failure.value.code == "verification_review_unavailable"
    assert failure.value.__context__ is None
    assert not db.change


class Settings:
    def __init__(self, value):
        self.value = value

    async def read_settings(self, keys):
        return {key: self.value for key in keys}


@pytest.mark.parametrize("value", [False, None, 1, "true"])
async def test_disabled_switch_never_calls_provider_or_reserves_credits(value):
    allowance, summaries = AsyncMock(), AsyncMock()
    embeddings, gateway = AsyncMock(), AsyncMock()
    ranker = Ranker(embeddings, gateway)
    reader = SettingsReader(Settings(value))
    service = AISearchService(
        eligibility=AsyncMock(),
        summaries=summaries,
        switch=reader,
        allowance=allowance,
        ranker=ranker,
    )
    assert (await service.run(str(STUDENT.id), "synthetic")).outcome is Outcome.SWITCH_OFF
    allowance.reserve.assert_not_awaited()
    embeddings.embed.assert_not_awaited()
    gateway.call.assert_not_awaited()
    summaries.text.assert_not_awaited()


def test_ai_route_reads_the_switch_for_each_request_before_composition():
    settings = Settings(False)
    app = create_app()
    app.state.ai_search_switch = SettingsReader(settings)
    app.dependency_overrides[authenticate] = lambda: STUDENT
    payload = {"key": str(ITEM.id)}
    with TestClient(app) as client:
        assert client.post("/ai-search/runs", json=payload).json()["outcome"] == "switch_off"
        settings.value = True
        response = client.post("/ai-search/runs", json=payload)
        assert response.status_code == 503 and response.json()["error"]["code"] == "not_configured"

        service = AsyncMock()
        service.run.return_value = Result(Outcome.EMPTY_POOL)
        app.state.ai_search_service = service
        assert client.post("/ai-search/runs", json=payload).json()["outcome"] == "empty_pool"
        service.run.assert_awaited_once_with(str(STUDENT.id), str(ITEM.id))

        settings.value = False
        assert client.post("/ai-search/runs", json=payload).json()["outcome"] == "switch_off"
        assert service.run.await_count == 1


def test_composed_ai_search_without_stored_switch_fails_closed():
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: STUDENT
    service = AsyncMock()
    service.run.return_value = Result(Outcome.EMPTY_POOL)
    app.state.ai_search_service = service
    with TestClient(app) as client:
        response = client.post("/ai-search/runs", json={"key": str(ITEM.id)})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "not_configured"
    service.run.assert_not_awaited()


def test_unreadable_switch_fails_closed_and_recovers_without_a_restart():
    settings = Settings(True)
    reader = SettingsReader(settings)
    app = create_app()
    app.state.ai_search_switch = reader
    service = AsyncMock()
    service.run.return_value = Result(Outcome.EMPTY_POOL)
    app.state.ai_search_service = service
    app.dependency_overrides[authenticate] = lambda: STUDENT
    payload = {"key": str(ITEM.id)}
    original = settings.read_settings

    async def unreadable(keys):
        raise RuntimeError("private driver text")

    with TestClient(app) as client:
        settings.read_settings = unreadable
        response = client.post("/ai-search/runs", json=payload)
        assert response.status_code == 503 and response.json()["error"]["code"] == "not_configured"
        assert "private" not in response.text
        service.run.assert_not_awaited()
        settings.read_settings = original
        assert client.post("/ai-search/runs", json=payload).json()["outcome"] == "empty_pool"
        assert service.run.await_count == 1


def test_authentication_and_verification_still_precede_the_switch_read():
    settings = Settings(True)
    app = create_app()
    app.state.ai_search_switch = SettingsReader(settings)
    app.state.ai_search_service = AsyncMock()
    with TestClient(app) as client:
        assert client.post("/ai-search/runs", json={"key": str(ITEM.id)}).status_code == 401
    app.dependency_overrides[authenticate] = lambda: replace(STUDENT, verified=False)
    with TestClient(app) as client:
        assert client.post("/ai-search/runs", json={"key": str(ITEM.id)}).status_code == 403
    app.state.ai_search_service.run.assert_not_awaited()
