"""AI usage records on PostgreSQL (#231): the ai_usage table, the store and the background job
of the running application.

    docker compose up -d --wait db
    cd backend
    SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest
"""

import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import asyncpg
import pytest
from fastapi.testclient import TestClient
from postgres import alembic, drop_database, new_database, query, requires_postgres, url

import app.ai.usage_store as usage_store
from app.ai.usage import Usage, log_usage
from app.ai.usage_store import KEEP, PostgresUsageStore, usage_reader
from app.auth.browser import CookieTransport
from app.auth.current_user import CurrentUser, authenticate
from app.auth.runtime import AuthSettings
from app.auth.tokens import AccessTokenConfig
from app.db import create_engine
from app.main import create_app

pytestmark = requires_postgres

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def usage(feature: str, kind: str = "llm", ok: bool = True) -> Usage:
    return Usage(feature, kind, "qwen3.5:4b-q4_K_M", 120, 40, 2, 1.25, ok)


async def test_the_store_writes_reads_a_window_and_forgets_old_rows():
    name = new_database()
    engine = create_engine(url(name))
    try:
        store = PostgresUsageStore(engine)
        await store.write(
            [
                (NOW - KEEP - timedelta(days=1), usage("forgotten")),
                (NOW - timedelta(days=40), usage("outside_window")),
                (NOW - timedelta(days=2), usage("chatbot")),
                (NOW - timedelta(hours=1), usage("knowledge_search", kind="embedding", ok=False)),
            ],
            forget_before=NOW - KEEP,
        )
        rows = query(name, "SELECT feature FROM ai_usage ORDER BY occurred_at")
        assert [row["feature"] for row in rows] == [
            "outside_window",
            "chatbot",
            "knowledge_search",
        ]

        window = await usage_reader(store, now=lambda: NOW)()
        assert window.records == (
            usage("chatbot"),
            usage("knowledge_search", kind="embedding", ok=False),
        )
    finally:
        await engine.dispose()
        drop_database(name)


def test_the_table_refuses_an_unknown_kind_and_negative_counts():
    name = new_database()
    try:
        for kind, tokens in (("image", 1), ("llm", -1)):
            with pytest.raises(asyncpg.CheckViolationError):
                query(
                    name,
                    "INSERT INTO ai_usage (occurred_at, feature, kind, model, prompt_tokens, "
                    "completion_tokens, attempts, seconds, ok) "
                    "VALUES (now(), 'chatbot', $1, 'm', $2, 0, 1, 0.1, true)",
                    kind,
                    tokens,
                )
    finally:
        drop_database(name)


def test_the_migration_goes_down_and_up_again():
    name = new_database()
    try:
        alembic(name, "downgrade", "cv_adaptations")
        assert query(name, "SELECT to_regclass('ai_usage') AS t")[0]["t"] is None
        alembic(name, "upgrade", "head")
        assert query(name, "SELECT to_regclass('ai_usage') AS t")[0]["t"] == "ai_usage"
    finally:
        drop_database(name)


def test_the_running_application_stores_the_ai_calls_and_reads_them_back(monkeypatch):
    monkeypatch.setattr(usage_store, "FLUSH_INTERVAL_S", 0.05)
    name = new_database()
    try:
        app = create_app(database_url=url(name))
        with TestClient(app) as client:
            log_usage(usage("chatbot"))
            for _ in range(100):
                if query(name, "SELECT count(*) AS n FROM ai_usage")[0]["n"]:
                    break
                time.sleep(0.05)
            window = client.portal.call(app.state.ai_usage_reader)
        assert window.records == (usage("chatbot"),)
        # After shutdown the recorder keeps nothing.
        log_usage(usage("after_shutdown"))
        assert query(name, "SELECT count(*) AS n FROM ai_usage")[0]["n"] == 1
    finally:
        drop_database(name)


def test_admin_dashboard_reads_real_30_day_postgres_usage():
    name = new_database()
    try:
        app = create_app(
            database_url=url(name),
            auth=AuthSettings(
                AccessTokenConfig(b"u" * 32, "usage-test", "usage-test"),
                CookieTransport("https://usage.example"),
            ),
        )
        app.dependency_overrides[authenticate] = lambda: CurrentUser(uuid4(), "admin", True)
        query(
            name,
            "INSERT INTO ai_usage (occurred_at,feature,kind,model,prompt_tokens,"
            "completion_tokens,attempts,seconds,ok) VALUES "
            "(now() - interval '2 days','chatbot','llm','synthetic',12,4,1,0.1,true),"
            "(now() - interval '40 days','old','llm','synthetic',99,99,1,0.1,true)",
        )
        with TestClient(app) as client:
            response = client.get("/admin/ai-usage")
        assert response.status_code == 200
        report = response.json()
        assert report["totals"]["calls"] == 1
        assert report["totals"]["prompt_tokens"] == 12
        assert report["items"][0]["feature"] == "chatbot"
        assert len(report["items"]) == 1
    finally:
        drop_database(name)
