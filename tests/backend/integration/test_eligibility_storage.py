"""The eligibility search on PostgreSQL (WBS-7.1, #46): the store with the real tables.

Run with the Compose database (backend/migrations/README.md):

    docker compose up -d --wait db
    cd backend
    SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest
"""

import json
from datetime import UTC, date, datetime
from uuid import uuid4

from postgres import add_user, drop_database, new_database, query, requires_postgres, url

from app.db import Database, create_engine
from app.eligibility.db_store import SqlEligibilityStore
from app.eligibility.service import EligibilityService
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
