"""Real PostgreSQL and application HTTP composition, with scripted local model."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import asyncpg
import httpx
import pytest
from fastapi.testclient import TestClient
from postgres import add_user, alembic, drop_database, new_database, query, requires_postgres, url

from app.ai import AISettings
from app.auth.current_user import CurrentUser, authenticate
from app.chatbot.runtime import ChatRuntimeConfig
from app.main import create_app

pytestmark = requires_postgres


@pytest.fixture
def database():
    name = new_database()
    try:
        yield name
    finally:
        drop_database(name)


def person(database, role):
    user = CurrentUser(id=uuid4(), role=role, verified=True)
    add_user(database, user.id, role)
    query(database, "UPDATE users SET verified_at=now() WHERE id=$1", user.id)
    return user


def test_chat_runtime_uses_real_opportunities_and_one_run(database):
    student, other, owner = (person(database, r) for r in ("student", "student", "owner"))
    institution = uuid4()
    query(database, "INSERT INTO institutions(id,name) VALUES($1,'Demo')", institution)
    current = {"user": owner}
    opportunity = None
    provider_calls = []
    fail = False

    def provider(request):
        body = json.loads(request.content)
        provider_calls.append(body)
        if fail:
            return httpx.Response(503, json={"error": "unavailable"})
        if not any(m["role"] == "tool" for m in body["messages"]):
            message = {
                "tool_calls": [
                    {
                        "id": "lookup",
                        "type": "function",
                        "function": {
                            "name": "search_opportunities",
                            "arguments": '{"query":"robotics"}',
                        },
                    }
                ]
            }
        else:
            assert "Robotics internship" in json.dumps(body["messages"])
            message = {
                "content": json.dumps(
                    {
                        "kind": "answer",
                        "language": "en",
                        "text": "The robotics internship is available.",
                        "source_ids": [f"opportunity:{opportunity}"],
                    }
                )
            }
        return httpx.Response(200, json={"choices": [{"message": message}]})

    app = create_app(
        database_url=url(database),
        chat_config=ChatRuntimeConfig(AISettings(llm_max_retries=0), httpx.MockTransport(provider)),
    )
    app.dependency_overrides[authenticate] = lambda: current["user"]
    with TestClient(app) as client:
        response = client.post(
            "/opportunities",
            json={
                "title": "Robotics internship",
                "description": "Robotics lab research.",
                "institution_id": str(institution),
                "deadline": (datetime.now(UTC) + timedelta(days=9)).isoformat(),
                "publish": True,
            },
        )
        assert response.status_code == 201, response.text
        opportunity = response.json()["id"]
        current["user"] = student
        conversation = client.post("/chat/conversations").json()["conversation_id"]
        body = {"conversation_id": conversation, "key": str(uuid4()), "text": "Robotics?"}
        assert client.post("/chat/messages", json=body).json()["outcome"] == "switch_off"
        assert not provider_calls
        query(
            database,
            """
            INSERT INTO app_settings(key,value,updated_at) VALUES
            ('ai_feature.chatbot','true'::jsonb,now()) ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value
        """,
        )
        fail = True
        assert client.post("/chat/messages", json=body).status_code == 503
        assert (
            query(database, "SELECT used_count FROM ai_monthly_usage WHERE user_id=$1", student.id)[
                0
            ][0]
            == 0
        )
        assert len(client.get(f"/chat/conversations/{conversation}").json()["messages"]) == 1
        fail = False
        result = client.post("/chat/messages", json=body)
        assert result.status_code == 200, result.text
        assert result.json()["message"]["sources"][0]["id"] == opportunity
        calls = len(provider_calls)
        assert client.post("/chat/messages", json=body).json() == result.json()
        assert len(provider_calls) == calls
        assert client.post("/chat/messages", json={**body, "text": "Different"}).status_code == 409
        next_body = {**body, "key": str(uuid4()), "text": "Other robotics opportunities?"}
        assert client.post("/chat/messages", json=next_body).json()["outcome"] == "ok"
        assert (
            query(database, "SELECT used_count FROM ai_monthly_usage WHERE user_id=$1", student.id)[
                0
            ][0]
            == 1
        )
        assert len(client.get(f"/chat/conversations/{conversation}").json()["messages"]) == 4
        current["user"] = other
        assert client.get(f"/chat/conversations/{conversation}").status_code == 404
        assert client.post("/chat/messages", json=body).status_code == 404
        current["user"] = None
        assert client.get(f"/chat/conversations/{conversation}").status_code == 401


def test_chat_migration_round_trip(database):
    assert query(database, "SELECT to_regclass('chat_turn_receipts') IS NOT NULL")[0][0]
    alembic(database, "downgrade", "password_reset_jobs")
    assert not query(database, "SELECT to_regclass('chat_turn_receipts') IS NOT NULL")[0][0]
    assert query(database, "SELECT to_regclass('password_reset_jobs') IS NOT NULL")[0][0]
    alembic(database, "upgrade", "chat_conversations")
    assert query(database, "SELECT to_regclass('chat_turn_receipts') IS NOT NULL")[0][0]


async def test_chat_lock_allows_unrelated_fk_insert_but_refuses_concurrent_turn(database):
    student = person(database, "student")
    app = create_app(
        database_url=url(database), chat_config=ChatRuntimeConfig(AISettings(), turn_timeout_s=30)
    )
    async with app.router.lifespan_context(app):
        runtime = app.state.chat_service
        async with runtime.service(str(student.id)) as chat:
            assert chat.turn_timeout_s == 30
            connection = await asyncpg.connect(url(database))
            try:
                await connection.execute("SET lock_timeout = '1s'")
                await connection.execute(
                    "INSERT INTO conversations(id, student_id) VALUES($1,$2)", uuid4(), student.id
                )
                with pytest.raises(asyncpg.LockNotAvailableError):
                    await connection.fetchrow(
                        "SELECT id FROM users WHERE id=$1 FOR NO KEY UPDATE NOWAIT", student.id
                    )
            finally:
                await connection.close()
