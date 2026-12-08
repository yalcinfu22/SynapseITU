"""HTTP behaviour of GET /knowledge-search (WBS-10.1, ADR-0004)."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.knowledge_search.repository import InMemoryKnowledgeSearchRepository
from app.knowledge_search.service import KnowledgeSearchService
from app.main import create_app

BOARD = uuid4()


@pytest.fixture
def repo():
    return InMemoryKnowledgeSearchRepository()


@pytest.fixture
def client(repo):
    service = KnowledgeSearchService(repo, None)
    return TestClient(create_app(knowledge_search_service=service))


def test_anyone_searches_without_an_account(client, repo):
    question, answer = uuid4(), uuid4()
    repo.add_post(question, BOARD, "question", "Can I apply?", title="GPA limit")
    repo.add_post(answer, BOARD, "reply", "A GPA of 2.5 is enough.", parent_id=question)

    resp = client.get("/knowledge-search", params={"q": "gpa"})

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["mode"] == "full_text" and body["answer_found"] is True
    assert {i["post_id"] for i in body["items"]} == {str(question), str(answer)}
    item = next(i for i in body["items"] if i["post_id"] == str(answer))
    assert item == {
        "post_id": str(answer),
        "thread_id": str(question),
        "board_id": str(BOARD),
        "kind": "reply",
        "thread_title": "GPA limit",
        "excerpt": "A GPA of 2.5 is enough.",
        "link": f"/posts/{question}#post-{answer}",
    }


def test_no_match_says_no_answer_found(client):
    body = client.get("/knowledge-search", params={"q": "housing"}).json()
    assert body == {"items": [], "mode": "full_text", "answer_found": False}


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"q": ""},
        {"q": "   "},
        {"q": "x" * 501},
        {"q": "gpa", "limit": 0},
        {"q": "a", "limit": 11},
    ],
)
def test_bad_queries_are_422(client, params):
    resp = client.get("/knowledge-search", params=params)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_failed"


def test_without_storage_it_is_503():
    resp = TestClient(create_app()).get("/knowledge-search", params={"q": "gpa"})
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "not_configured"
