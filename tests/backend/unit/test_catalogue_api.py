"""GET /catalogue/terms: the entries for the picker and their names in the two languages."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, get_current_user
from app.catalogue import ENTRIES
from app.main import create_app

URL = "/catalogue/terms"


@pytest.fixture
def client():
    app = create_app()
    user = CurrentUser(id=uuid4(), role="owner", verified=True)
    app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app) as test_client:
        yield test_client


def names(client, **params) -> list[str]:
    answer = client.get(URL, params=params)
    assert answer.status_code == 200
    return [item["name"] for item in answer.json()["items"]]


def test_a_spelling_gives_its_entry_with_both_names(client):
    answer = client.get(URL, params={"kind": "skill", "q": "makine og"})
    assert answer.status_code == 200
    assert answer.headers["cache-control"] == "private, max-age=3600"
    assert answer.json()["items"] == [
        {"name": "Machine learning", "tr": "Makine öğrenmesi", "matched": "Makine öğrenmesi"}
    ]
    assert client.get(URL, params={"kind": "skill", "q": "ReactJS"}).json()["items"][0] == {
        "name": "React",
        "tr": "React",
        "matched": "React.js",
    }


def test_the_order_is_exact_then_the_start_then_a_word_then_a_part(client):
    assert names(client, kind="skill", q="java")[:2] == ["Java", "JavaScript"]
    # a word starts with it; "scikit-learn" does not have "learning"
    assert names(client, kind="skill", q="learning", limit=20) == [
        "Deep learning",
        "Machine learning",
    ]
    assert names(client, kind="skill", q="sql", limit=20) == [
        "SQL",  # it is the name
        "Microsoft SQL Server",  # the spelling "SQL Server" starts with it
        "SQLite",
        "MySQL",  # only a part
        "NoSQL",
        "PostgreSQL",
    ]
    # a word that starts with it ("Back end", "Front end") before a part ("Blender")
    assert names(client, kind="skill", q="end")[:4] == [
        "Backend development",
        "Frontend development",
        "Blender",
        "Data engineering",
    ]


def test_the_kind_and_the_limit(client):
    assert names(client, kind="interest", q="python") == []
    assert names(client, kind="interest", q="yapay zeka") == ["Artificial intelligence"]
    assert len(names(client, kind="skill", q="a")) == 10
    assert len(names(client, kind="skill", q="a", limit=20)) == 20


def test_with_no_text_it_gives_all_entries_of_the_kind(client):
    answer = client.get(URL, params={"kind": "interest"}).json()["items"]
    interests = sorted(
        (t for t in ENTRIES if "interest" in t.kinds), key=lambda t: t.name.casefold()
    )
    # Each row has the other spellings and the kind, so a page can map stored texts itself.
    assert answer == [
        {"name": t.name, "tr": t.tr, "aliases": list(t.aliases), "kind": "interest"}
        for t in interests
    ]


@pytest.mark.parametrize(
    "params",
    [
        {"kind": "language", "q": "en"},
        {"q": "react"},  # the kind is necessary
        {"kind": "skill", "q": "x" * 51},
        {"kind": "skill", "q": "react", "limit": 21},
        {"kind": "skill", "q": "react", "limit": 0},
    ],
)
def test_a_wrong_request_gives_422(client, params):
    assert client.get(URL, params=params).status_code == 422


def test_it_needs_a_login_and_documents_its_errors():
    app = create_app()
    with TestClient(app) as anonymous:
        assert anonymous.get(URL, params={"kind": "skill", "q": "react"}).status_code == 401
    responses = app.openapi()["paths"][URL]["get"]["responses"]
    assert set(responses) == {"200", "401", "403", "422"}


MATCH = "/catalogue/terms/match"


def test_match_gives_the_entry_of_each_text_or_null(client):
    texts = ["ReactJS", "makine ogrenmesi", "Underwater basket weaving", "React" + " " * 46]
    answer = client.post(MATCH, json={"kind": "skill", "texts": texts})
    assert answer.status_code == 200
    assert answer.headers["cache-control"] == "private"
    # A text of more than 50 characters is not looked up, even when it is a spelling.
    assert answer.json() == {
        "items": [
            {"text": "ReactJS", "name": "React"},
            {"text": "makine ogrenmesi", "name": "Machine learning"},
            {"text": "Underwater basket weaving", "name": None},
            {"text": "React" + " " * 46, "name": None},
        ]
    }
    assert client.post(MATCH, json={"kind": "interest", "texts": ["Python"]}).json() == {
        "items": [{"text": "Python", "name": None}]
    }


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "language", "texts": ["en"]},
        {"kind": "skill", "texts": ["React"] * 51},
        {"texts": ["React"]},
    ],
)
def test_match_gives_422_for_a_wrong_kind_or_more_than_50_texts(client, body):
    assert client.post(MATCH, json=body).status_code == 422


def test_match_needs_a_login_and_documents_its_errors():
    app = create_app()
    with TestClient(app) as anonymous:
        answer = anonymous.post(MATCH, json={"kind": "skill", "texts": ["React"]})
        assert answer.status_code == 401
    responses = app.openapi()["paths"][MATCH]["post"]["responses"]
    assert set(responses) == {"200", "401", "403", "422"}
