"""The search reads the details of an opportunity, the type of its institution and the
working-time preference of the profile from PostgreSQL."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from postgres import add_user, drop_database, new_database, query, requires_postgres, url

from app.auth.current_user import CurrentUser
from app.db import Database, create_engine
from app.eligibility.db_store import SqlEligibilityStore
from app.eligibility.service import EligibilityService
from app.opportunities.db_repository import SqlOpportunityRepository
from app.opportunities.schemas import OpportunityCreate
from app.opportunities.service import OpportunityService

pytestmark = requires_postgres


@pytest.fixture(scope="module")
def database():
    name = new_database()
    yield name
    drop_database(name)


@pytest.fixture
async def engine(database):
    engine = create_engine(url(database))
    yield engine
    await engine.dispose()


async def test_the_filters_and_the_preference_come_from_the_stored_records(database, engine):
    hospital = uuid4()
    query(
        database,
        "INSERT INTO institutions (id, name, kind) VALUES ($1, 'Şehir Hastanesi', 'hospital')",
        hospital,
    )
    owner = CurrentUser(id=uuid4(), role="owner", verified=True)
    add_user(database, owner.id, "owner")
    student = uuid4()
    add_user(database, student, "student")
    query(
        database,
        "INSERT INTO student_profiles (user_id, preferences) "
        """VALUES ($1, '{"locations": [], "work_time": "part_time"}'::jsonb)""",
        student,
    )
    db = Database(engine)
    opportunities = OpportunityService(SqlOpportunityRepository(db))
    created = await opportunities.create(
        owner,
        OpportunityCreate(
            title="Clinical data assistant",
            description="Records.",
            institution_id=hospital,
            deadline=datetime.now(UTC) + timedelta(days=9),
            work_time="part_time",
            location_type="hybrid",
            city="Ankara",
            tags=["Sağlık verisi"],
            publish=True,
        ),
    )
    service = EligibilityService(SqlEligibilityStore(db, opportunities))

    found = await service.search(
        str(student),
        filters={"work_time": "part_time", "institution_kind": "hospital", "tag": "saglik"},
    )
    [evaluation] = found.items
    o = evaluation.opportunity
    assert o.id == str(created.id)
    assert (o.work_time, o.location_type, o.city, o.tags, o.institution_kind) == (
        "part_time",
        "hybrid",
        "Ankara",
        ["Sağlık verisi"],
        "hospital",
    )
    assert found.work_time == "part_time"

    none = await service.search(str(student), filters={"institution_kind": "university"})
    assert none.items == [] and none.hint == "relax_filters"
