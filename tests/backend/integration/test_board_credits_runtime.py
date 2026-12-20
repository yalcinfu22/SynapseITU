"""Exercise board rewards through the app and its real PostgreSQL ledger."""

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from postgres import add_user, drop_database, new_database, query, requires_postgres, url

from app.auth.current_user import CurrentUser, authenticate
from app.boards.service import NoBoardEvents
from app.main import create_app

pytestmark = requires_postgres


@pytest.fixture
def database():
    name = new_database()
    try:
        yield name
    finally:
        drop_database(name)


def student(database):
    user = CurrentUser(id=uuid4(), role="student", verified=True)
    add_user(database, user.id, role="student")
    query(database, "UPDATE users SET verified_at=now() WHERE id=$1", user.id)
    return user


def set_rewards(database):
    for key, value in (
        ("verified_user_post_reward", "3"),
        ("answer_upvote_reward", "4"),
        ("accepted_answer_reward", "7"),
    ):
        query(
            database,
            "INSERT INTO app_settings(key,value,updated_at) VALUES ($1,$2::jsonb,now()) "
            "ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value",
            key,
            value,
        )


def create_question(client):
    board = client.get("/boards/general").json()["id"]
    response = client.post(
        f"/boards/{board}/threads",
        json={"kind": "question", "title": "Question", "body": "A useful question"},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def balance(client):
    response = client.get("/credits/ai-allowance")
    assert response.status_code == 200, response.text
    return response.json()["credit_balance"]


def test_board_rewards_are_visible_on_credit_balance_and_deduplicated(database):
    asker, answerer = student(database), student(database)
    set_rewards(database)
    current = {"user": asker}
    app = create_app(database_url=url(database))
    app.dependency_overrides[authenticate] = lambda: current["user"]
    with TestClient(app) as client:
        question = create_question(client)
        assert balance(client) == 3
        current["user"] = answerer
        response = client.post(f"/posts/{question}/replies", json={"body": "An answer"})
        assert response.status_code == 201, response.text
        answer = response.json()["id"]
        assert balance(client) == 3
        assert client.post(f"/posts/{answer}/votes", json={"value": 1}).status_code == 403

        current["user"] = asker
        # Upvote, withdraw, then re-add. The vote changes, but payment happens once.
        for _ in range(3):
            response = client.post(f"/posts/{answer}/votes", json={"value": 1})
            assert response.status_code == 200, response.text
        response = client.post(f"/posts/{question}/accepted-answer", json={"answer_id": answer})
        assert response.status_code == 200, response.text
        assert (
            client.post(
                f"/posts/{question}/accepted-answer", json={"answer_id": answer}
            ).status_code
            == 409
        )
        assert balance(client) == 3

        current["user"] = answerer
        assert balance(client) == 14

    assert (
        query(
            database,
            "SELECT count(*) FROM credit_reward_events WHERE kind='upvote'",
        )[0][0]
        == 1
    )
    assert (
        query(
            database,
            "SELECT count(*) FROM credit_reward_events WHERE kind='acceptance'",
        )[0][0]
        == 1
    )
    assert (
        query(
            database,
            "SELECT event_key FROM credit_entries GROUP BY event_key "
            "HAVING count(*) <> 2 OR sum(amount) <> 0",
        )
        == []
    )
    assert (
        query(
            database,
            "SELECT boost_payout_amount FROM credit_notification_outbox WHERE question_id=$1",
            UUID(question),
        )[0][0]
        == 0
    )


class RejectPost(NoBoardEvents):
    async def post_created(self, post):
        raise RuntimeError("downstream write failed")


def test_failed_downstream_event_rolls_back_post_and_credit(database):
    user = student(database)
    set_rewards(database)
    app = create_app(database_url=url(database))
    app.dependency_overrides[authenticate] = lambda: user
    app.state.board_service.events.downstream = RejectPost()
    with TestClient(app, raise_server_exceptions=False) as client:
        board = client.get("/boards/general").json()["id"]
        response = client.post(
            f"/boards/{board}/threads",
            json={"kind": "discussion", "title": "Rollback", "body": "Not committed"},
        )
        assert response.status_code == 500
        assert balance(client) == 0
    assert query(database, "SELECT count(*) FROM posts WHERE author_id=$1", user.id)[0][0] == 0
    assert query(database, "SELECT count(*) FROM credit_reward_events")[0][0] == 0
    assert query(database, "SELECT count(*) FROM credit_transactions")[0][0] == 0
