"""The other person of an interest request on PostgreSQL: name, and e-mail once accepted."""

from uuid import uuid4

import pytest
from postgres import drop_database, new_database, query, requires_postgres, url
from test_application_storage import published

from app.applications.db_repository import SqlContacts, SqlInterestRequestRepository
from app.applications.interest_service import InterestRequestService
from app.applications.schemas import InterestCreate
from app.auth.current_user import CurrentUser
from app.auth.user_directory import SqlUserDirectory
from app.db import Database, create_engine
from app.opportunities.db_repository import SqlOpportunityRepository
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


def person(database, role, name):
    user = CurrentUser(id=uuid4(), role=role, verified=True)
    query(
        database,
        "INSERT INTO users (id, email, name, password_hash, role, verified_at)"
        " VALUES ($1, $2, $3, 'unused', $4, now())",
        user.id,
        f"{name.split()[0].lower()}-{user.id.hex[:6]}@example.test",
        name,
        role,
    )
    return user


async def test_the_email_is_shared_only_after_acceptance(database, engine):
    institution = uuid4()
    query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution)
    db = Database(engine)
    opportunities = OpportunityService(SqlOpportunityRepository(db))
    service = InterestRequestService(
        SqlInterestRequestRepository(db),
        opportunities,
        directory=SqlUserDirectory(db),
        contacts=SqlContacts(db),
    )
    owner = person(database, "owner", "Owner Person")
    student = person(database, "student", "Student Person")
    opportunity = await published(opportunities, owner, institution)

    request, _ = await service.send(student, opportunity.id, InterestCreate(message="Hello"))
    before = (await service.other_parties(owner, [request]))[request.id]
    assert (before.name, before.email) == ("Student Person", None)

    accepted = await service.decide(owner, request.id, "accepted")
    student_side = (await service.other_parties(student, [accepted]))[accepted.id]
    owner_side = (await service.other_parties(owner, [accepted]))[accepted.id]
    assert student_side.name == "Owner Person"
    assert student_side.email.startswith("owner-")
    assert owner_side.name == "Student Person"
    assert owner_side.email.startswith("student-")
