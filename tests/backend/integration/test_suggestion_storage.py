"""The terms of public data for the suggestions, on PostgreSQL (ADR-0003)."""

import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import URL, text
from test_database_baseline import alembic, psql

from app.db import Database, create_engine
from app.suggestions.db_repository import SqlSuggestionRepository
from app.suggestions.service import SuggestionService

pytestmark = pytest.mark.skipif(
    os.environ.get("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Set SYNAPSEITU_TEST_POSTGRES=1 with Compose running",
)

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def database_url():
    """A disposable database at the newest schema, never the development database."""
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    config = json.loads(result.stdout)["services"]["db"]
    environment = config["environment"]
    port = next(item["published"] for item in config["ports"] if item["target"] == 5432)
    name = f"synapseitu_test_{uuid4().hex}"
    psql("postgres", "-c", f"CREATE DATABASE {name} TEMPLATE template0")
    try:
        alembic(name, "upgrade", "head")
        yield URL.create(
            drivername="postgresql+asyncpg",
            username=environment["POSTGRES_USER"],
            password=environment["POSTGRES_PASSWORD"],
            host="127.0.0.1",
            port=int(port),
            database=name,
        )
    finally:
        psql("postgres", "-c", f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture
async def database(database_url):
    engine = create_engine(database_url.render_as_string(hide_password=False))
    try:
        yield Database(engine)
    finally:
        await engine.dispose()


async def _opportunity(database, status, requirements, *, published=None):
    """``published``: whether it was ever published; by default, every status but a draft."""
    session = database.session()
    institution = (await session.execute(text("SELECT id FROM institutions LIMIT 1"))).scalar()
    if institution is None:
        institution = uuid4()
        await session.execute(
            text("INSERT INTO institutions (id, name) VALUES (:id, 'Test University')"),
            {"id": institution},
        )
    opportunity = uuid4()
    await session.execute(
        text(
            "INSERT INTO opportunities (id, institution_id, title, description, deadline,"
            " status, published_at) VALUES (:id, :institution, 'T', 'D', now() + interval"
            " '30 days', :status, CASE WHEN :published THEN now() ELSE NULL END)"
        ),
        {
            "id": opportunity,
            "institution": institution,
            "status": status,
            "published": status != "draft" if published is None else published,
        },
    )
    for position, (rule_type, threshold) in enumerate(requirements):
        await session.execute(
            text(
                "INSERT INTO opportunity_requirements (id, opportunity_id, position,"
                " rule_type, threshold) VALUES (:id, :opportunity, :position, :rule_type,"
                " CAST(:threshold AS jsonb))"
            ),
            {
                "id": uuid4(),
                "opportunity": opportunity,
                "position": position,
                "rule_type": rule_type,
                "threshold": json.dumps(threshold),
            },
        )
    return institution


async def test_terms_come_from_published_opportunities_and_programs_never_drafts(database):
    async with database.transaction():
        institution = await _opportunity(
            database,
            "open",
            [
                ("skill", {"skill": "Quantum annealing"}),
                ("field_of_study", {"fields": ["Physics"]}),
            ],
        )
        await _opportunity(
            database,
            "draft",
            [("skill", {"skill": "Secret draft skill"}), ("field_of_study", {"fields": ["Draft"]})],
        )
        # A draft archived without ever being published stays private (review of #263).
        await _opportunity(
            database,
            "archived",
            [
                ("skill", {"skill": "Never published skill"}),
                ("field_of_study", {"fields": ["Never published field"]}),
            ],
            published=False,
        )
        # An opportunity that was published and then archived stays public.
        await _opportunity(
            database,
            "archived",
            [("skill", {"skill": "Archived skill"}), ("field_of_study", {"fields": ["Geology"]})],
        )
        source = uuid4()
        session = database.session()
        await session.execute(
            text(
                "INSERT INTO import_sources (id, institution_id, source_key, source_type,"
                " base_url, external_university_id) VALUES (:id, :institution, 'test',"
                " 'dummy_api', 'http://example.test', 'u1')"
            ),
            {"id": source, "institution": institution},
        )
        for external, department, archived in (("p1", "Chemistry", False), ("p2", "Old", True)):
            await session.execute(
                text(
                    "INSERT INTO university_records (id, source_id, record_type, external_id,"
                    " name, description, source_url, payload_hash, payload, archived_at)"
                    " VALUES (:id, :source, 'program', :external, 'P', 'D', 'http://e.test',"
                    " 'h', CAST(:payload AS jsonb),"
                    " CASE WHEN :archived THEN now() ELSE NULL END)"
                ),
                {
                    "id": uuid4(),
                    "source": source,
                    "external": external,
                    "payload": json.dumps({"department": department}),
                    "archived": archived,
                },
            )

    repository = SqlSuggestionRepository(database)

    assert set(await repository.terms("skill")) == {"Quantum annealing", "Archived skill"}
    assert set(await repository.terms("field_of_study")) == {"Physics", "Geology", "Chemistry"}
    assert await repository.terms("interest") == []

    service = SuggestionService(repository)
    assert [s.value for s in await service.suggest("skill", "quantum")] == ["Quantum annealing"]
    assert await service.suggest("skill", "secret") == []
    assert await service.suggest("skill", "never") == []
