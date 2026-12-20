from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.admin.ai_usage import UsageSnapshot
from app.ai.usage import Usage, UsageSink
from app.auth.browser import CookieTransport
from app.auth.current_user import CurrentUser, authenticate
from app.auth.runtime import AuthSettings
from app.auth.tokens import AccessTokenConfig
from app.main import create_app

PATH = "/admin/ai-usage"
ADMIN = CurrentUser(uuid4(), "admin", True)
START = datetime(2026, 12, 1, tzinfo=UTC)
END = datetime(2026, 12, 2, tzinfo=UTC)


def application(actor, reader=None):
    app = create_app(
        database_url="postgresql://unused@example.test/unused",
        auth=AuthSettings(
            AccessTokenConfig(b"u" * 32, "usage-test", "usage-test"),
            CookieTransport("https://usage.example"),
        ),
        ai_usage_reader=reader,
    )
    app.dependency_overrides[authenticate] = lambda: actor
    return app


@pytest.mark.parametrize(
    ("actor", "status_code"),
    [
        (None, 401),
        (CurrentUser(uuid4(), "student", True), 403),
        (CurrentUser(uuid4(), "owner", True), 403),
        (CurrentUser(uuid4(), "admin", True, True), 403),
    ],
)
def test_unauthorized_requests_do_not_call_reader(actor, status_code):
    reader = AsyncMock()
    with TestClient(application(actor, reader)) as client:
        assert client.get(PATH).status_code == status_code
    reader.assert_not_called()


def test_runtime_without_reader_reports_unconfigured_instead_of_zero():
    with TestClient(application(ADMIN)) as client:
        response = client.get(PATH)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "ai_usage_not_configured"


def test_returns_count_only_aggregates_and_is_read_only():
    records: list[Usage] = []
    sink: UsageSink = records.append
    sink(Usage("chatbot", "llm", "synthetic model", 20, 10, 1, 0.5, True))
    sink(Usage("chatbot", "llm", "synthetic retry", 5, 1, 2, 1.5, False))
    sink(Usage("chatbot", "embedding", "synthetic embedding", 8, 0, 1, 0.1, True))
    reader = AsyncMock(return_value=UsageSnapshot(START, END, records))
    with TestClient(application(ADMIN, reader)) as client:
        response = client.get(PATH)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        report = response.json()
        assert report["starts_at"] == "2026-12-01T00:00:00Z"
        assert report["ends_at"] == "2026-12-02T00:00:00Z"
        assert report["totals"] == {
            "calls": 3,
            "failed_calls": 1,
            "prompt_tokens": 33,
            "completion_tokens": 11,
        }
        embeddings, llm = report["items"]
        assert embeddings["kind"] == "embedding" and embeddings["prompt_tokens"] == 8
        assert llm == {
            "feature": "chatbot",
            "kind": "llm",
            "calls": 2,
            "failed_calls": 1,
            "prompt_tokens": 25,
            "completion_tokens": 11,
        }
        assert "synthetic" not in response.text
        assert client.post(PATH).status_code == 405
    reader.assert_awaited_once_with()


def test_empty_source_is_distinct_from_reader_failure():
    reader = AsyncMock(return_value=UsageSnapshot(START, END, ()))
    with TestClient(application(ADMIN, reader)) as client:
        empty = client.get(PATH)
        assert empty.status_code == 200
        assert empty.json()["items"] == []
        assert empty.json()["totals"]["calls"] == 0
        reader.side_effect = OSError("private source diagnostic")
        failed = client.get(PATH)
        assert failed.status_code == 503
        assert failed.json()["error"]["code"] == "ai_usage_unavailable"
        assert "private source diagnostic" not in failed.text
