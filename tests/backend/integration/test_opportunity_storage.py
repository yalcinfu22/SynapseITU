"""PostgreSQL storage of opportunities (WBS-5.1): migration 002 and the SQL repository.

Run with the Compose database (backend/migrations/README.md):

    docker compose up -d --wait db
    cd backend
    SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest

To run only this file, add ``-c pyproject.toml``: with a path outside ``backend/``, pytest does
not find the settings (``asyncio_mode``) otherwise.

Every test module creates and drops its own databases; the development database is untouched.
"""

import asyncio
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import pytest
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.auth.current_user import CurrentUser, authenticate
from app.db import create_engine, session_factory
from app.errors import ApiError
from app.main import create_app
from app.opportunities.db_repository import SqlOpportunityRepository
from app.opportunities.models import Opportunity, Requirement
from app.opportunities.schemas import OpportunityCreate
from app.opportunities.service import OpportunityService

pytestmark = pytest.mark.skipif(
    os.environ.get("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Set SYNAPSEITU_TEST_POSTGRES=1 with the local Compose database running",
)


BACKEND = Path(__file__).resolve().parents[3] / "backend"
USER = os.environ.get("POSTGRES_USER", "synapseitu")
PASSWORD = os.environ.get("POSTGRES_PASSWORD", "synapseitu-local")
PORT = os.environ.get("DB_PORT", "5432")
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def url(database: str) -> str:
    return f"postgresql://{USER}:{PASSWORD}@127.0.0.1:{PORT}/{database}"


def admin(sql: str) -> None:
    async def run():
        connection = await asyncpg.connect(url("postgres"))
        try:
            await connection.execute(sql)
        finally:
            await connection.close()

    asyncio.run(run())


def alembic(database: str, *args: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": url(database)},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def new_database(revision: str = "head") -> str:
    name = f"synapseitu_test_{uuid4().hex}"
    admin(f"CREATE DATABASE {name} TEMPLATE template0")
    if revision:
        alembic(name, "upgrade", revision)
    return name


def drop_database(name: str) -> None:
    admin(f"DROP DATABASE {name} WITH (FORCE)")


def query(database: str, sql: str, *args):
    async def run():
        connection = await asyncpg.connect(url(database))
        try:
            return await connection.fetch(sql, *args)
        finally:
            await connection.close()

    return asyncio.run(run())


@pytest.fixture(scope="module")
def database():
    """One database at the newest migration for the module; tests use their own IDs."""
    name = new_database()
    yield name
    drop_database(name)


@pytest.fixture
async def engine(database):
    engine = create_engine(url(database))
    yield engine
    await engine.dispose()


@pytest.fixture
def repository(engine):
    return SqlOpportunityRepository(session_factory(engine))


@pytest.fixture
async def institution(engine):
    institution_id = uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            text("INSERT INTO institutions (id, name) VALUES (:id, 'Demo University')"),
            {"id": institution_id},
        )
    return institution_id


@pytest.fixture
def new_owner(engine):
    """Creates an opportunity owner in ``users`` (opportunities.owner_id refers to it)."""

    async def create() -> UUID:
        user_id = uuid4()
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO users (id, email, name, password_hash, role) "
                    "VALUES (:id, :email, 'Owner', 'not-a-real-hash', 'owner')"
                ),
                {"id": user_id, "email": f"{user_id}@demo.edu"},
            )
        return user_id

    return create


def opportunity(institution_id, owner_id=None, **overrides) -> Opportunity:
    """``owner_id`` None is a system-managed record, which the schema allows (WBS-14.7)."""
    data = {
        "id": uuid4(),
        "owner_id": owner_id,
        "institution_id": institution_id,
        "title": "Research assistant, NLP lab",
        "description": "Turkish language models.",
        "deadline": NOW + timedelta(days=30),
        "status": "open",
        "created_at": NOW,
        "updated_at": NOW,
        "published_at": NOW,
        "requirements": [
            Requirement(uuid4(), "language", {"code": "tr", "min": "C1"}, True, 2.5),
            Requirement(uuid4(), "skill", {"skill": "PyTorch"}, False, 1.0),
        ],
    }
    return Opportunity(**{**data, **overrides})


# --- Migration 002 ---


def test_migration_002_upgrades_downgrades_and_upgrades_again():
    name = new_database()
    try:
        tables = "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        column = """SELECT 1 FROM information_schema.columns
                    WHERE table_name = 'opportunities' AND column_name = 'published_at'"""
        assert "opportunity_requirements" in {r["tablename"] for r in query(name, tables)}
        assert query(name, column)

        alembic(name, "downgrade", "001")
        assert "opportunity_requirements" not in {r["tablename"] for r in query(name, tables)}
        assert not query(name, column)

        alembic(name, "upgrade", "head")
        head = ScriptDirectory(str(BACKEND / "migrations")).get_current_head()
        assert query(name, "SELECT version_num FROM alembic_version")[0][0] == head
    finally:
        drop_database(name)


def test_migration_002_gives_existing_public_opportunities_a_publication_time():
    name = new_database("001")
    try:
        institution_id, open_id, draft_id = uuid4(), uuid4(), uuid4()
        query(name, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution_id)
        for opportunity_id, status in [(open_id, "open"), (draft_id, "draft")]:
            query(
                name,
                """INSERT INTO opportunities (id, institution_id, title, description, deadline,
                   status, created_at) VALUES ($1, $2, 't', 'd', $3, $4, $5)""",
                opportunity_id,
                institution_id,
                NOW + timedelta(days=1),
                status,
                NOW,
            )
        alembic(name, "upgrade", "002")
        published = dict(query(name, "SELECT id, published_at FROM opportunities"))
        assert published[open_id] == NOW
        assert published[draft_id] is None
    finally:
        drop_database(name)


# --- The repository ---


async def test_an_opportunity_is_stored_and_read_back_exactly(repository, institution):
    stored = opportunity(institution)
    async with repository.transaction():
        await repository.add(stored)
    async with repository.transaction():
        assert await repository.get(stored.id) == stored


async def test_update_saves_the_fields_and_replaces_the_requirements(repository, institution):
    stored = opportunity(institution)
    async with repository.transaction():
        await repository.add(stored)
    stored.title = "New title"
    stored.status = "closed"
    stored.requirements = [Requirement(uuid4(), "degree_level", {"min": "master"}, True, 1.0)]
    async with repository.transaction():
        await repository.update(stored)
    async with repository.transaction():
        assert await repository.get(stored.id) == stored


async def test_lists_by_owner_newest_first_and_open_ones(repository, institution, new_owner):
    owner = await new_owner()
    older = opportunity(institution, owner, created_at=NOW - timedelta(hours=1))
    newer = opportunity(institution, owner, status="draft", published_at=None)
    other = opportunity(institution)
    async with repository.transaction():
        for item in (older, newer, other):
            await repository.add(item)
    async with repository.transaction():
        assert [o.id for o in await repository.list_by_owner(owner)] == [newer.id, older.id]
        open_ids = [o.id for o in await repository.list_open()]
    assert older.id in open_ids and other.id in open_ids and newer.id not in open_ids
    # Each open opportunity comes with its requirements (WBS-7.1, 8.2 and 10.3 use them).
    assert next(o for o in await _open(repository) if o.id == older.id).requirements


async def _open(repository):
    async with repository.transaction():
        return await repository.list_open()


async def test_institution_exists(repository, institution):
    async with repository.transaction():
        assert await repository.institution_exists(institution)
        assert not await repository.institution_exists(uuid4())


async def test_a_failed_transaction_saves_nothing(repository, institution):
    stored = opportunity(institution)
    with pytest.raises(RuntimeError, match="stop"):
        async with repository.transaction():
            await repository.add(stored)
            raise RuntimeError("stop")
    async with repository.transaction():
        assert await repository.get(stored.id) is None


async def test_the_repository_refuses_work_outside_a_transaction(repository):
    with pytest.raises(RuntimeError, match="outside repository.transaction"):
        await repository.get(uuid4())


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("rule_type", "'age'"),
        ("threshold", "'[1]'::jsonb"),
        ("weight", "101"),
        ("weight", "'NaN'"),
        ("position", "-1"),
    ],
)
async def test_the_database_rejects_an_invalid_requirement(
    engine, repository, institution, column, value
):
    stored = opportunity(institution, requirements=[])
    async with repository.transaction():
        await repository.add(stored)
    values = {
        "rule_type": "'skill'",
        "threshold": """'{"skill": "SQL"}'::jsonb""",
        "weight": "1",
        "position": "0",
    }
    values[column] = value
    with pytest.raises(IntegrityError):
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO opportunity_requirements "
                    "(id, opportunity_id, position, rule_type, threshold, weight) VALUES "
                    f"(:id, :opportunity, {values['position']}, {values['rule_type']}, "
                    f"{values['threshold']}, {values['weight']})"
                ),
                {"id": uuid4(), "opportunity": stored.id},
            )


async def test_the_database_rejects_a_public_opportunity_without_a_publication_time(
    repository, institution
):
    with pytest.raises(IntegrityError):
        async with repository.transaction():
            await repository.add(opportunity(institution, status="open", published_at=None))


# --- The service on the database ---


class FailingBoards:
    async def opportunity_published(self, opportunity):
        raise RuntimeError("board creation failed")


def owner(user_id=None):
    return CurrentUser(id=user_id or uuid4(), role="owner", verified=True)


def form(institution_id, publish=False):
    return OpportunityCreate(
        title="Research assistant",
        description="Vision lab.",
        institution_id=institution_id,
        deadline=NOW + timedelta(days=10),
        requirements=[{"rule_type": "skill", "threshold": {"skill": "PyTorch"}}],
        publish=publish,
    )


async def test_the_service_runs_the_whole_workflow_on_the_database(
    repository, institution, new_owner
):
    service = OpportunityService(repository, clock=lambda: NOW)
    user = owner(await new_owner())
    draft = await service.create(user, form(institution))
    assert (await service.publish(user, draft.id)).status == "open"
    assert (await service.close(user, draft.id)).status == "closed"
    assert (await service.reopen(user, draft.id)).status == "open"
    stored = await service.get(None, draft.id)
    assert stored.status == "open" and stored.published_at == NOW
    assert draft.id in [o.id for o in await service.list_open()]


async def test_an_unknown_institution_is_a_field_error_on_the_database(repository):
    with pytest.raises(ApiError) as error:
        await OpportunityService(repository, clock=lambda: NOW).create(owner(), form(uuid4()))
    assert [f.field for f in error.value.fields] == ["institution_id"]


async def test_a_failing_board_creation_undoes_the_publication(repository, institution, new_owner):
    """WBS-14.7: an opportunity and its board are written in one transaction."""
    user = owner(await new_owner())
    draft = await OpportunityService(repository, clock=lambda: NOW).create(user, form(institution))
    failing = OpportunityService(repository, events=FailingBoards(), clock=lambda: NOW)
    with pytest.raises(RuntimeError, match="board creation failed"):
        await failing.publish(user, draft.id)
    stored = await failing.get(user, draft.id)
    assert stored.status == "draft" and stored.published_at is None


# --- The running app ---


def test_the_app_stores_opportunities_in_postgresql(database):
    institution_id = uuid4()
    query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution_id)
    user = owner()
    query(
        database,
        "INSERT INTO users (id, email, name, password_hash, role) "
        "VALUES ($1, $2, 'Owner', 'not-a-real-hash', 'owner')",
        user.id,
        f"{user.id}@demo.edu",
    )
    app = create_app(database_url=url(database))
    app.dependency_overrides[authenticate] = lambda: user
    body = {
        "title": "Research assistant",
        "description": "Vision lab.",
        "institution_id": str(institution_id),
        "deadline": (datetime.now(UTC) + timedelta(days=10)).isoformat(),
        "requirements": [{"rule_type": "skill", "threshold": {"skill": "PyTorch"}}],
        "publish": True,
    }
    with TestClient(app) as client:
        created = client.post("/opportunities", json=body)
        assert created.status_code == 201, created.text
        opportunity_id = created.json()["id"]
        assert client.get(f"/opportunities/{opportunity_id}").json()["status"] == "open"
    rows = query(
        database,
        "SELECT rule_type, threshold FROM opportunity_requirements WHERE opportunity_id = $1",
        UUID(opportunity_id),
    )
    assert [(r["rule_type"], r["threshold"]) for r in rows] == [("skill", '{"skill": "PyTorch"}')]


async def test_two_changes_at_the_same_time_run_one_after_the_other(
    repository, institution, new_owner
):
    """The opportunity is locked during a change (SELECT ... FOR UPDATE): when two publish
    requests for the same draft arrive at once, the second waits, then sees an open
    opportunity and is refused. Without the lock, both would read "draft" and both would
    publish (review of #68)."""
    service = OpportunityService(repository, clock=lambda: NOW)
    user = owner(await new_owner())
    draft = await service.create(user, form(institution))
    results = await asyncio.gather(
        service.publish(user, draft.id), service.publish(user, draft.id), return_exceptions=True
    )
    published = [r for r in results if not isinstance(r, Exception)]
    refused = [r for r in results if isinstance(r, ApiError)]
    assert len(published) == 1 and published[0].status == "open"
    assert [e.code for e in refused] == ["invalid_status_change"]


async def test_one_query_reads_an_opportunity_with_and_without_requirements(
    repository, institution
):
    """The joined read of _load (review of #68): requirements in their order, and an
    opportunity without requirements still comes back once, with an empty list."""
    with_requirements = opportunity(institution)
    without = opportunity(institution, requirements=[])
    async with repository.transaction():
        await repository.add(with_requirements)
        await repository.add(without)
    async with repository.transaction():
        assert await repository.get(with_requirements.id) == with_requirements
        assert (await repository.get(without.id)).requirements == []
        locked = await repository.get(with_requirements.id, for_update=True)
    assert locked == with_requirements
    open_ids = [o.id for o in await _open(repository)]
    assert open_ids.count(with_requirements.id) == 1 and open_ids.count(without.id) == 1


async def wait_for_a_lock_wait(engine) -> None:
    """Returns when a session of this database waits for a row lock."""
    sql = text(
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    for _ in range(200):
        async with engine.connect() as connection:
            if await connection.scalar(sql):
                return
        await asyncio.sleep(0.02)
    raise AssertionError("nothing waited for the lock")


async def test_a_change_that_waited_for_the_lock_reads_the_new_requirements(
    engine, repository, institution, new_owner
):
    """Second review of #68: publication waits while another transaction replaces the
    requirements, then must see (and keep) the new ones. A joined locking read kept the
    requirements of its old snapshot and wrote them back."""
    service = OpportunityService(repository, clock=lambda: NOW)
    user = owner(await new_owner())
    draft = await service.create(user, form(institution))
    python = Requirement(uuid4(), "skill", {"skill": "Python"}, True, 1.0)
    locked, release = asyncio.Event(), asyncio.Event()

    async def edit():
        async with repository.transaction():
            current = await repository.get(draft.id, for_update=True)
            current.title, current.requirements = "Updated opportunity", [python]
            await repository.update(current)
            locked.set()
            await release.wait()  # commits only after publication waits for the lock

    editing = asyncio.create_task(edit())
    await locked.wait()
    publishing = asyncio.create_task(service.publish(user, draft.id))
    await wait_for_a_lock_wait(engine)
    release.set()
    await editing
    published = await publishing

    assert (published.status, published.title) == ("open", "Updated opportunity")
    assert published.requirements == [python]
    stored = await service.get(user, draft.id)
    assert stored.requirements == [python]


async def test_the_engine_reads_committed_and_hides_parameters(engine):
    """Review of #68: the locking reads rely on READ COMMITTED, stated in app/db.py; a failing
    statement shows its SQL but not SQLAlchemy's list of values (they can be secrets once auth
    uses the engine). The driver's own message can still quote a value it could not convert,
    so error messages are never shown to clients (ADR-0004 handlers answer 500 without them)."""
    async with engine.connect() as connection:
        level = await connection.scalar(text("SHOW transaction_isolation"))
        assert level == "read committed"
        with pytest.raises(IntegrityError) as error:
            await connection.execute(
                text("INSERT INTO opportunities (id) VALUES (:id)"), {"id": uuid4()}
            )
    assert "hidden due to hide_parameters" in str(error.value)
    assert "[parameters:" not in str(error.value)
