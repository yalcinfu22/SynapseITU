"""Applicant names and opportunity members on PostgreSQL (FR-50)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from postgres import drop_database, new_database, query, requires_postgres, url
from test_application_storage import Profiles, published

from app.applications.db_repository import SqlApplicationRepository, SqlPeople
from app.applications.service import ApplicationService
from app.auth.current_user import CurrentUser
from app.boards.db_repository import SqlBoardRepository
from app.boards.service import BoardService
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


@pytest.fixture
def institution(database):
    institution_id = uuid4()
    query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution_id)
    return institution_id


def person(database, role, name):
    user = CurrentUser(id=uuid4(), role=role, verified=True)
    query(
        database,
        "INSERT INTO users (id, email, name, password_hash, role, verified_at)"
        " VALUES ($1, $2, $3, 'unused', $4, now())",
        user.id,
        f"{user.id}@example.test",
        name,
        role,
    )
    return user


def services(engine):
    database = Database(engine)
    boards = BoardService(SqlBoardRepository(database))
    opportunities = OpportunityService(SqlOpportunityRepository(database), events=boards)
    boards.opportunities = opportunities
    applications = ApplicationService(
        SqlApplicationRepository(database),
        opportunities,
        profiles=Profiles(),
        memberships=boards,
        people=SqlPeople(database),
    )
    return opportunities, applications


async def test_names_for_the_owner_and_members_for_insiders(database, engine, institution):
    opportunities, applications = services(engine)
    owner = person(database, "owner", "Owner Name")
    first = person(database, "student", "Ayşe Yılmaz")
    second = person(database, "student", "Mehmet Demir")
    outsider = person(database, "student", "Outside Student")
    opportunity = await published(opportunities, owner, institution)

    accepted, _ = await applications.apply(first, opportunity.id)
    await applications.apply(second, opportunity.id)
    listed = await applications.applicants(owner, opportunity.id)
    assert sorted(v.student_name for v in listed) == ["Ayşe Yılmaz", "Mehmet Demir"]

    assert (await applications.members(None, opportunity.id)).count == 0
    await applications.change_status(owner, accepted.application.id, "accepted")

    today = datetime.now(UTC).date()
    for viewer in (owner, first):
        view = await applications.members(viewer, opportunity.id)
        assert [(m.user_id, m.name, m.since) for m in view.members] == [
            (first.id, "Ayşe Yılmaz", today)
        ]
    for viewer in (second, outsider, None):
        view = await applications.members(viewer, opportunity.id)
        assert (view.count, view.members) == (1, None)


async def test_a_membership_that_ended_is_not_counted(database, engine, institution):
    opportunities, applications = services(engine)
    owner = person(database, "owner", "Owner Name")
    student = person(database, "student", "Former Member")
    opportunity = await published(opportunities, owner, institution)
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    query(
        database,
        "INSERT INTO memberships (id, user_id, opportunity_id, start_date, end_date)"
        " VALUES ($1, $2, $3, $4, $4)",
        uuid4(),
        student.id,
        opportunity.id,
        yesterday,
    )
    assert (await applications.members(owner, opportunity.id)).members == []
