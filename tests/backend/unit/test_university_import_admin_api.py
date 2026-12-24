from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.errors import install_error_handlers
from app.university_import.admin_api import create_admin_import_router

RUNS_URL = "/admin/university-import/runs"


@pytest.fixture
def run_summary():
    timestamp = datetime(2026, 11, 29, tzinfo=UTC)
    return {
        "id": uuid4(),
        "started_at": timestamp,
        "finished_at": timestamp,
        "outcome": "partial",
        "succeeded_sources": 1,
        "failed_sources": 1,
    }


def make_client(user):
    connection = SimpleNamespace(fetch=AsyncMock(), fetchrow=AsyncMock())

    async def current_user():
        return user

    async def get_connection():
        return connection

    app = FastAPI()
    install_error_handlers(app)
    app.dependency_overrides[authenticate] = current_user
    app.include_router(create_admin_import_router(get_connection))
    return TestClient(app), connection


@pytest.mark.parametrize(
    ("user", "status", "code"),
    [
        (None, 401, "not_authenticated"),
        (CurrentUser(uuid4(), "student", verified=True, suspended=False), 403, "forbidden"),
        (CurrentUser(uuid4(), "owner", verified=True, suspended=False), 403, "forbidden"),
        (CurrentUser(uuid4(), "admin", verified=True, suspended=True), 403, "account_suspended"),
    ],
)
def test_import_status_rejects_unauthorized_users(user, status, code):
    client, connection = make_client(user)

    for url in (RUNS_URL, f"{RUNS_URL}/{uuid4()}"):
        response = client.get(url)
        assert response.status_code == status
        assert response.json()["error"]["code"] == code
    connection.fetch.assert_not_called()
    connection.fetchrow.assert_not_called()


def test_admin_can_list_recent_runs(run_summary):
    client, connection = make_client(CurrentUser(uuid4(), "admin", verified=True))
    connection.fetch.return_value = [run_summary]

    response = client.get(RUNS_URL, params={"limit": 5})

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()[0]["failed_sources"] == 1
    assert response.json()[0]["succeeded_sources"] == 1
    assert connection.fetch.await_args.args[1:] == (5,)
    assert client.get(RUNS_URL, params={"limit": 101}).status_code == 422


def test_admin_can_read_failed_source_details(run_summary):
    client, connection = make_client(CurrentUser(uuid4(), "admin", verified=True))
    connection.fetchrow.return_value = run_summary
    connection.fetch.return_value = [
        {
            "source_key": "mit-eecs-phd",
            "source_url": "https://catalog.mit.edu/",
            "last_success_at": run_summary["started_at"],
            "status": "failed",
            "attempts": 4,
            "records_seen": 0,
            "records_changed": 0,
            "records_archived": 0,
            "error_reason": "HTTP 503",
            "started_at": run_summary["started_at"],
            "finished_at": run_summary["finished_at"],
        }
    ]

    response = client.get(f"{RUNS_URL}/{run_summary['id']}")

    assert response.status_code == 200
    [source] = response.json()["sources"]
    assert source["source_key"] == "mit-eecs-phd"
    assert source["source_url"] == "https://catalog.mit.edu/"
    assert source["error_reason"] == "HTTP 503"
    assert datetime.fromisoformat(source["last_success_at"]) == run_summary["started_at"]
    assert connection.fetch.await_args.args[1:] == (run_summary["id"],)


def test_unknown_import_run_returns_404():
    client, connection = make_client(CurrentUser(uuid4(), "admin", verified=True))
    connection.fetchrow.return_value = None

    assert client.get(f"{RUNS_URL}/{uuid4()}").status_code == 404
    connection.fetch.assert_not_called()


def test_admin_gets_safe_error_if_report_read_fails(caplog):
    client, connection = make_client(CurrentUser(uuid4(), "admin", verified=True))
    connection.fetch.side_effect = RuntimeError("private database details")

    response = client.get(RUNS_URL)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "import_status_unavailable"
    assert "private database details" not in response.text
    assert "Could not read university import report" in caplog.text
    assert "private database details" not in caplog.text
