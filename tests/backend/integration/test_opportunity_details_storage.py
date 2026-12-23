"""Work time, location, project status, tags and contact of an opportunity on PostgreSQL."""

from datetime import UTC, datetime, timedelta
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
from app.opportunities.db_repository import SqlOpportunityRepository
from app.opportunities.schemas import OpportunityCreate, OpportunityUpdate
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


async def test_details_are_saved_read_and_cleared(database, engine):
    institution = uuid4()
    query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution)
    owner = CurrentUser(id=uuid4(), role="owner", verified=True)
    add_user(database, owner.id, "owner")
    service = OpportunityService(SqlOpportunityRepository(Database(engine)))
    created = await service.create(
        owner,
        OpportunityCreate(
            title="RA",
            description="Lab.",
            institution_id=institution,
            deadline=datetime.now(UTC) + timedelta(days=9),
            work_time="full_time",
            location_type="on_site",
            city="Ankara",
            project_status="planned",
            tags=["NLP", "Turkish"],
            contact={"email": "lab@itu.edu.tr", "url": "https://lab.example.test"},
            publish=True,
        ),
    )
    stored = await service.get(None, created.id)
    assert (stored.work_time, stored.location_type, stored.city, stored.project_status) == (
        "full_time",
        "on_site",
        "Ankara",
        "planned",
    )
    assert stored.tags == ["NLP", "Turkish"]
    assert stored.contact == {"email": "lab@itu.edu.tr", "url": "https://lab.example.test"}

    await service.update(
        owner, created.id, OpportunityUpdate(location_type="remote", tags=[], contact=None)
    )
    changed = await service.get(None, created.id)
    assert (changed.location_type, changed.city, changed.tags, changed.contact) == (
        "remote",
        None,
        [],
        None,
    )


async def test_the_database_rejects_details_the_api_would_refuse(database):
    conn = await asyncpg.connect(url(database))
    try:
        for column, value in (
            ("work_time", "'weekends'"),
            ("location_type", "'moon'"),
            ("project_status", "'maybe'"),
            ("city", "''"),
            ("tags", "array['1','2','3','4','5','6','7','8','9','10','11']"),
            ("contact", "'[]'::jsonb"),
        ):
            with pytest.raises(asyncpg.CheckViolationError):
                await conn.execute(f"UPDATE opportunities SET {column} = {value}")
    finally:
        await conn.close()


def test_the_migration_goes_down_and_up_again():
    name = new_database()
    try:
        alembic(name, "downgrade", "chat_conversations")
        columns = {
            row[0]
            for row in query(
                name,
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='opportunities'",
            )
        }
        assert not {"work_time", "location_type", "city", "tags", "contact"} & columns
        alembic(name, "upgrade", "head")
    finally:
        drop_database(name)
