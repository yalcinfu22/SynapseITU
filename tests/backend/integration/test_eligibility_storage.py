"""The eligibility search on PostgreSQL (WBS-7.1, #46): the store with the real tables.

Run with the Compose database (backend/migrations/README.md):

    docker compose up -d --wait db
    cd backend
    SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest
"""

import json
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from postgres import add_user, drop_database, new_database, query, requires_postgres, url

from app.auth.current_user import CurrentUser, authenticate
from app.db import Database, create_engine
from app.eligibility.db_store import SqlEligibilityStore
from app.eligibility.service import EligibilityService
from app.main import create_app
from app.opportunities.db_repository import SqlOpportunityRepository
from app.opportunities.service import OpportunityService

pytestmark = requires_postgres

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


async def test_the_search_reads_opportunities_and_the_profile_from_the_tables():
    name = new_database()
    try:
        institution, student, other, vision, nlp = (uuid4() for _ in range(5))
        query(name, "INSERT INTO institutions (id, name) VALUES ($1, 'ITU')", institution)
        add_user(name, student, "student")
        add_user(name, other, "student")
        query(
            name,
            "INSERT INTO student_profiles (user_id, education, skills) "
            "VALUES ($1, $2::jsonb, $3::jsonb)",
            student,
            json.dumps([{"degree_level": "bachelor", "field": "Computer Engineering"}]),
            json.dumps(["Python", "PyTorch"]),
        )
        for opportunity, title, skill in ((vision, "Vision", "PyTorch"), (nlp, "NLP", "Rust")):
            query(
                name,
                "INSERT INTO opportunities (id, institution_id, title, description, deadline, "
                "status, created_at, published_at) VALUES ($1, $2, $3, 'd', $4, 'open', $5, $5)",
                opportunity,
                institution,
                title,
                datetime(2026, 12, 31, tzinfo=UTC),
                NOW,
            )
            query(
                name,
                "INSERT INTO opportunity_requirements (id, opportunity_id, position, rule_type, "
                "threshold, must_have, weight) VALUES ($1, $2, 0, 'skill', $3::jsonb, true, 1)",
                uuid4(),
                opportunity,
                json.dumps({"skill": skill}),
            )

        engine = create_engine(url(name))
        try:
            database = Database(engine)
            store = SqlEligibilityStore(
                database, OpportunityService(SqlOpportunityRepository(database))
            )
            service = EligibilityService(store, today=lambda: date(2026, 12, 18))

            found = await service.search(str(student), filters={"institution": "ITU"})
            verdicts = {e.opportunity.title: e.verdict for e in found.items}
            assert verdicts == {"Vision": "eligible", "NLP": "not_eligible"}
            assert await store.profile(str(other)) is None  # a user with no profile row
        finally:
            await engine.dispose()
    finally:
        drop_database(name)


@pytest.fixture(scope="module")
def english_b2():
    """An open opportunity with the must-have requirement English B2."""
    name = new_database()
    try:
        institution, owner, opportunity = uuid4(), uuid4(), uuid4()
        query(name, "INSERT INTO institutions (id, name) VALUES ($1, 'ITU')", institution)
        add_user(name, owner, "owner")
        query(
            name,
            "INSERT INTO opportunities (id, owner_id, institution_id, title, description, "
            "deadline, status, published_at) VALUES ($1, $2, $3, 'Tutor', 'd', $4, 'open', $5)",
            opportunity,
            owner,
            institution,
            datetime.now(UTC) + timedelta(days=9),
            NOW,
        )
        query(
            name,
            "INSERT INTO opportunity_requirements (id, opportunity_id, position, rule_type, "
            "threshold, must_have, weight) VALUES ($1, $2, 0, 'language', $3::jsonb, true, 1)",
            uuid4(),
            opportunity,
            json.dumps({"code": "en", "min": "B2"}),
        )
        yield name, opportunity
    finally:
        drop_database(name)


@pytest.mark.parametrize(
    ("languages", "reason"),
    [
        ([{"code": "en", "level": "C1"}], None),
        ([{"code": "en", "level": "B1"}], "language_too_low"),
        ([{"code": "de", "level": "C1"}], "language_missing"),
        ([], "missing_profile_data"),
    ],
)
def test_the_languages_of_the_profile_decide_on_the_application(english_b2, languages, reason):
    """The running application: the same stored profile for the search and the application."""
    name, opportunity = english_b2
    student = uuid4()
    add_user(name, student, "student")
    query(
        name,
        "INSERT INTO student_profiles (user_id, languages) VALUES ($1, $2::jsonb)",
        student,
        json.dumps(languages),
    )
    app = create_app(database_url=url(name))
    app.dependency_overrides[authenticate] = lambda: CurrentUser(student, "student", True)
    with TestClient(app, raise_server_exceptions=False) as client:
        [found] = client.get("/eligibility/opportunities").json()["items"]
        response = client.post(f"/opportunities/{opportunity}/applications")

    assert [r["reason"] for r in found["unmet"] + found["cannot_check"]] == (
        [reason] if reason else []
    )
    if reason is None:
        assert (found["verdict"], response.status_code) == ("eligible", 201), response.text
    else:
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "not_eligible"
        assert reason in response.text
