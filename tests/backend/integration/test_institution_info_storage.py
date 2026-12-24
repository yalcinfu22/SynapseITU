"""The type, city, website and description of an institution on PostgreSQL."""

from uuid import uuid4

import asyncpg
import pytest
from postgres import (
    add_user,
    alembic,
    drop_database,
    new_database,
    query,
    requires_postgres,
    url,
)

from app.auth.current_user import CurrentUser
from app.db import Database, create_engine
from app.errors import ApiError
from app.opportunities.db_repository import SqlOpportunityRepository
from app.opportunities.schemas import InstitutionUpdate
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


def institution(database, name="Demo"):
    found = uuid4()
    query(database, "INSERT INTO institutions (id, name) VALUES ($1, $2)", found, name)
    return found


def owner_of(database, institution_id):
    owner = CurrentUser(id=uuid4(), role="owner", verified=True)
    add_user(database, owner.id, "owner")
    query(database, "UPDATE users SET institution_id=$1 WHERE id=$2", institution_id, owner.id)
    return owner


async def test_an_owner_of_the_institution_saves_and_clears_its_information(database, engine):
    itu, other = institution(database, "İTÜ"), institution(database, "Other")
    owner = owner_of(database, itu)
    service = OpportunityService(SqlOpportunityRepository(Database(engine)))
    assert (await service.my_institution(owner)).id == itu

    await service.update_institution(
        owner,
        itu,
        InstitutionUpdate(
            kind="university", city="İstanbul", website="https://www.itu.edu.tr", about="Tech."
        ),
    )
    stored = await service.get_institution(itu)
    assert (stored.name, stored.kind, stored.city, stored.website, stored.about) == (
        "İTÜ",
        "university",
        "İstanbul",
        "https://www.itu.edu.tr",
        "Tech.",
    )
    listed = {i.id: i for i in await service.list_institutions()}
    assert listed[itu].kind == "university" and listed[other].kind is None

    await service.update_institution(owner, itu, InstitutionUpdate(city=None))
    assert (await service.get_institution(itu)).city is None
    assert (await service.get_institution(itu)).kind == "university"

    with pytest.raises(ApiError) as refused:
        await service.update_institution(owner, other, InstitutionUpdate(kind="hospital"))
    assert refused.value.code == "not_institution_member"
    assert (await service.get_institution(other)).kind is None


async def test_the_database_rejects_information_the_api_would_refuse(database):
    found = institution(database)
    conn = await asyncpg.connect(url(database))
    try:
        for column, value in (("kind", "'castle'"), ("city", "''"), ("about", "repeat('x', 1001)")):
            with pytest.raises(asyncpg.CheckViolationError):
                await conn.execute(
                    f"UPDATE institutions SET {column} = {value} WHERE id = $1", found
                )
    finally:
        await conn.close()


def test_the_migration_goes_down_and_up_again():
    name = new_database()
    try:
        alembic(name, "downgrade", "opportunity_details")
        columns = {
            row[0]
            for row in query(
                name,
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='institutions'",
            )
        }
        assert columns == {"id", "name", "website"}
        alembic(name, "upgrade", "head")
    finally:
        drop_database(name)
