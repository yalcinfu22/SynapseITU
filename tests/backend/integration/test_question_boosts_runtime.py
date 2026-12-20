"""Actual app and migrated ledger: idempotent holds, payout and refund."""

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from postgres import add_user, drop_database, new_database, query, requires_postgres, url

from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app

pytestmark = requires_postgres


@pytest.fixture
def database():
    name = new_database()
    try:
        yield name
    finally:
        drop_database(name)


def person(database):
    user = CurrentUser(id=uuid4(), role="student", verified=True)
    add_user(database, user.id, role="student")
    query(database, "UPDATE users SET verified_at=now() WHERE id=$1", user.id)
    return user


@pytest.mark.parametrize("mode", ["refund", "close", "accept"])
def test_question_boost_flow(database, mode):
    query(
        database,
        "INSERT INTO app_settings(key,value,updated_at) VALUES "
        "('verified_user_post_reward','10'::jsonb,now()),"
        "('minimum_question_boost','5'::jsonb,now()) "
        "ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value",
    )
    asker, answerer = person(database), person(database)
    current = {"user": asker}
    app = create_app(database_url=url(database))
    app.dependency_overrides[authenticate] = lambda: current["user"]
    with TestClient(app) as client:
        board = client.get("/boards/general").json()["id"]
        question = client.post(
            f"/boards/{board}/threads",
            json={"kind": "question", "title": "Boost me", "body": "Question"},
        ).json()["id"]
        path = f"/credits/questions/{question}"
        body = {"request_id": str(uuid4()), "amount": 5}
        assert client.get(path).json()["balance"] == 10
        for _ in range(2):
            result = client.post(f"{path}/boost", json=body)
            assert result.status_code == 200, result.text
            assert result.json()["held_credits"] == 5
            assert result.json()["balance"] == 5

        newer = client.post(
            f"/boards/{board}/threads",
            json={"kind": "question", "title": "Newer question", "body": "Another question"},
        ).json()["id"]
        listing = f"/boards/{board}/threads?kind=question&limit=1"
        current["user"] = None  # public read without an authenticated account
        first = client.get(listing).json()["items"][0]
        assert first["thread"]["id"] == question and first["boost_credits"] == 5
        second = client.get(f"{listing}&offset=1").json()["items"][0]
        assert second["thread"]["id"] == newer and second["boost_credits"] == 0
        current["user"] = asker
        # The newer post earns another reward, which does not change the question escrow.
        assert client.get(path).json()["balance"] == 15

        if mode != "refund":
            current["user"] = answerer
            assert client.get(path).status_code == 403
            assert client.post(f"{path}/close").status_code == 403
            answer = client.post(f"/posts/{question}/replies", json={"body": "Answer"}).json()["id"]
            current["user"] = asker
            if mode == "accept":
                assert (
                    client.post(
                        f"/posts/{question}/accepted-answer", json={"answer_id": answer}
                    ).status_code
                    == 200
                )

        for _ in range(2):
            result = client.post(f"{path}/close")
            assert result.status_code == 200, result.text
            assert result.json()["closed"] and result.json()["held_credits"] == 0
            assert result.json()["balance"] == (20 if mode == "refund" else 15)
        assert client.post(f"{path}/boost", json=body).status_code == 409
        assert client.get(f"/posts/{question}").json()["thread"]["question_state"] == "closed"
        first = client.get(listing).json()["items"][0]
        assert first["thread"]["id"] == newer and first["boost_credits"] == 0
        second = client.get(f"{listing}&offset=1").json()["items"][0]
        assert second["thread"]["id"] == question and second["boost_credits"] == 0
        current["user"] = answerer
        if mode != "refund":
            assert client.get("/credits/ai-allowance").json()["credit_balance"] == (
                20 if mode == "accept" else 15
            )
    rows = query(
        database,
        "SELECT boost_payout_amount FROM credit_notification_outbox WHERE question_id=$1",
        UUID(question),
    )
    assert [r[0] for r in rows] == ([] if mode == "refund" else [5])
    assert (
        query(
            database,
            "SELECT event_key FROM credit_entries GROUP BY event_key "
            "HAVING count(*)<>2 OR sum(amount)<>0",
        )
        == []
    )
