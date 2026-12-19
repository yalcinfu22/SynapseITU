"""Hide and show on PostgreSQL through the running application (WBS-7.1, #139).

The real routes, the eligibility store, the marks store and the tables. The login is replaced
by a fixed verified student; the rows are test data.

    docker compose up -d --wait db
    cd backend
    SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest
"""

import json
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient
from postgres import add_user, drop_database, new_database, query, requires_postgres, url

from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app

pytestmark = requires_postgres

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
SEARCH = "/eligibility/opportunities"
HIDDEN = "/eligibility/hidden-opportunities"


def add_opportunity(database, institution, title, status="open", published=True):
    opportunity = uuid4()
    query(
        database,
        "INSERT INTO opportunities (id, institution_id, title, description, deadline, status, "
        "created_at, published_at) VALUES ($1, $2, $3, 'Python work.', $4, $5, $6, $7)",
        opportunity,
        institution,
        title,
        datetime(2027, 1, 31, tzinfo=UTC),
        status,
        NOW,
        NOW if published else None,
    )
    return str(opportunity)


def test_a_student_hides_an_opportunity_and_shows_it_again_on_the_database():
    name = new_database()
    try:
        institution, student, other = uuid4(), uuid4(), uuid4()
        query(name, "INSERT INTO institutions (id, name) VALUES ($1, 'ITU')", institution)
        for user in (student, other):
            add_user(name, user, "student")
            query(
                name,
                "INSERT INTO student_profiles (user_id, skills) VALUES ($1, $2::jsonb)",
                user,
                json.dumps(["Python"]),
            )
        vision = add_opportunity(name, institution, "Vision")
        nlp = add_opportunity(name, institution, "NLP")
        draft = add_opportunity(name, institution, "Draft", status="draft", published=False)

        app = create_app(database_url=url(name))
        current = [student]
        app.dependency_overrides[authenticate] = lambda: CurrentUser(
            id=current[0], role="student", verified=True
        )
        with TestClient(app, raise_server_exceptions=False) as client:

            def titles(**params):
                response = client.get(SEARCH, params=params)
                assert response.status_code == 200, response.text
                return {i["opportunity"]["title"]: i["hidden"] for i in response.json()["items"]}

            assert titles() == {"Vision": False, "NLP": False}

            assert client.post(f"{SEARCH}/{vision}/hide").status_code == 204
            assert client.post(f"{SEARCH}/{vision}/hide").status_code == 204  # no change
            assert titles() == {"NLP": False}
            assert titles(include_hidden="true") == {"Vision": True, "NLP": False}
            listed = client.get(HIDDEN).json()["items"]
            assert [i["opportunity"]["id"] for i in listed] == [vision] and listed[0]["hidden_at"]

            # The mark is of one student only: another student sees no change.
            current[0] = other
            assert titles(include_hidden="true") == {"Vision": False, "NLP": False}
            assert client.get(HIDDEN).json() == {"items": []}
            current[0] = student

            # A draft, an unknown id and a text that is no id: 404, and no mark is written.
            for unknown in (draft, str(uuid4()), "not-an-id"):
                response = client.post(f"{SEARCH}/{unknown}/hide")
                assert response.status_code == 404, response.text
                assert response.json()["error"]["code"] == "opportunity_not_found"
            assert query(name, "SELECT count(*) FROM hidden_opportunities")[0][0] == 1

            assert client.post(f"{SEARCH}/{vision}/show").status_code == 204
            assert client.post(f"{SEARCH}/{vision}/show").status_code == 204  # no mark: no error
            assert client.post(f"{SEARCH}/not-an-id/show").status_code == 204
            assert titles() == {"Vision": False, "NLP": False}

            # The mark goes away with the account (FR-09).
            assert client.post(f"{SEARCH}/{nlp}/hide").status_code == 204
            query(name, "DELETE FROM users WHERE id = $1", student)
            assert query(name, "SELECT count(*) FROM hidden_opportunities")[0][0] == 0
    finally:
        drop_database(name)
