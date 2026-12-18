"""PostgreSQL regressions for the CV Adaptor migration candidate."""

import asyncio
import subprocess
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from postgres import drop_database, new_database, requires_postgres, url

pytestmark = requires_postgres

ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS = ROOT / "backend" / "migrations"

CREDITS = "7bcd600bf9a7d5ea9826d8fc1806962a7e091439"
PROFILES = "0acd53c1eecdf1febcc0e1e5abec3e85a5d3adb5"

DIGEST = "a" * 64


def dependency_sql(name, revision):
    path = MIGRATIONS / name

    if path.exists():
        return path.read_text(encoding="utf-8")

    return subprocess.check_output(
        ["git", "show", f"{revision}:backend/migrations/{name}"],
        cwd=ROOT,
    ).decode("utf-8")


@pytest.fixture(scope="module")
def database():
    name = new_database("001")

    async def prepare():
        connection = await asyncpg.connect(url(name))

        try:
            async with connection.transaction():
                for filename, revision in (
                    ("cv_profiles.up.sql", PROFILES),
                    ("credit_allowance.up.sql", CREDITS),
                    ("credit_ledger.up.sql", CREDITS),
                ):
                    await connection.execute(dependency_sql(filename, revision))

                await connection.execute(
                    (MIGRATIONS / "cv_adaptations.up.sql").read_text(encoding="utf-8")
                )
        finally:
            await connection.close()

    try:
        asyncio.run(prepare())
        yield name
    finally:
        drop_database(name)


@pytest.fixture
async def connection(database):
    conn = await asyncpg.connect(url(database))

    try:
        yield conn
    finally:
        await conn.close()


async def create_student(connection):
    student, document, run = uuid4(), uuid4(), uuid4()

    await connection.execute(
        """
        INSERT INTO users
            (id, email, name, password_hash, role, verified_at)
        VALUES ($1, $2, 'Test Student', 'fixture-hash', 'student', now())
        """,
        student,
        f"{student}@example.test",
    )

    await connection.execute(
        "INSERT INTO student_profiles (user_id) VALUES ($1)",
        student,
    )

    await connection.execute(
        """
        INSERT INTO cv_documents
            (id, user_id, storage_key, size_bytes,
             consent_version, consented_at, uploaded_at)
        VALUES ($1, $2, $3, 1000, $4, now(), now())
        """,
        document,
        student,
        uuid4(),
        DIGEST,
    )

    await connection.execute(
        """
        INSERT INTO credit_cv_runs
            (id, user_id, request_key, cost, state)
        VALUES ($1, $2, $3, 0, 'succeeded')
        """,
        run,
        student,
        str(uuid4()),
    )

    return student, document, run


@pytest.fixture
async def records(connection):
    student, document, run = await create_student(connection)
    institution, opportunity = uuid4(), uuid4()

    await connection.execute(
        "INSERT INTO institutions (id, name) VALUES ($1, 'Test University')",
        institution,
    )

    await connection.execute(
        """
        INSERT INTO opportunities
            (id, institution_id, title, description, deadline, status)
        VALUES
            ($1, $2, 'Research position', 'Python',
             now() + interval '7 days', 'open')
        """,
        opportunity,
        institution,
    )

    return student, document, run, opportunity


async def save(connection, records, *, assessments=None):
    student, document, run, opportunity = records
    adaptation = uuid4()

    if assessments is None:
        assessments = '[{"requirement_id":"python","status":"met","evidence_ids":["ev-1"]}]'

    await connection.execute(
        """
        INSERT INTO cv_adaptations
            (id, student_id, cv_document_id, opportunity_id,
             credit_run_id, consent_version, source_digest,
             requirements_digest, assessments)
        VALUES ($1, $2, $3, $4, $5, $6, $6, $6, $7::jsonb)
        """,
        adaptation,
        student,
        document,
        opportunity,
        run,
        DIGEST,
        assessments,
    )

    return adaptation


async def add_suggestion(connection, adaptation):
    await connection.execute(
        """
        INSERT INTO cv_suggestions (adaptation_id, ordinal, payload)
        VALUES ($1, 0, '{"kind":"highlight","evidence_ids":["ev-1"]}')
        """,
        adaptation,
    )


async def test_suggestion_decision_defaults_to_pending(connection, records):
    adaptation = await save(connection, records)
    await add_suggestion(connection, adaptation)

    assert (
        await connection.fetchval(
            "SELECT decision FROM cv_suggestions WHERE adaptation_id = $1",
            adaptation,
        )
        == "pending"
    )

    await connection.execute(
        """
        UPDATE cv_suggestions SET decision = 'accepted'
        WHERE adaptation_id = $1 AND ordinal = 0
        """,
        adaptation,
    )

    assert (
        await connection.fetchval(
            "SELECT decision FROM cv_suggestions WHERE adaptation_id = $1",
            adaptation,
        )
        == "accepted"
    )


async def test_cv_cannot_belong_to_another_student(connection, records):
    student, _, run, opportunity = records
    _, foreign_document, _ = await create_student(connection)

    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await save(
            connection,
            (student, foreign_document, run, opportunity),
        )


async def test_credit_run_cannot_belong_to_another_student(connection, records):
    student, document, _, opportunity = records
    _, _, foreign_run = await create_student(connection)

    with pytest.raises(asyncpg.ForeignKeyViolationError):
        async with connection.transaction():
            await save(
                connection,
                (student, document, foreign_run, opportunity),
            )


async def test_credit_run_cannot_create_two_adaptations(connection, records):
    await save(connection, records)

    with pytest.raises(asyncpg.UniqueViolationError):
        await save(connection, records)


@pytest.mark.parametrize("payload", ["{}", "[]", "null", '"invalid"'])
async def test_invalid_assessment_payload(connection, records, payload):
    with pytest.raises(asyncpg.CheckViolationError):
        await save(connection, records, assessments=payload)


async def test_invalid_suggestion_decision(connection, records):
    adaptation = await save(connection, records)
    await add_suggestion(connection, adaptation)

    with pytest.raises(asyncpg.CheckViolationError):
        await connection.execute(
            """
            UPDATE cv_suggestions SET decision = 'invalid'
            WHERE adaptation_id = $1
            """,
            adaptation,
        )


@pytest.mark.parametrize(
    "parent",
    ["cv_documents", "credit_cv_runs", "student_profiles", "opportunities"],
)
async def test_parent_erasure_removes_adaptation_and_suggestions(connection, records, parent):
    adaptation = await save(connection, records)
    await add_suggestion(connection, adaptation)

    student, document, run, opportunity = records

    commands = {
        "cv_documents": ("DELETE FROM cv_documents WHERE id = $1", document),
        "credit_cv_runs": ("DELETE FROM credit_cv_runs WHERE id = $1", run),
        "student_profiles": (
            "DELETE FROM student_profiles WHERE user_id = $1",
            student,
        ),
        "opportunities": ("DELETE FROM opportunities WHERE id = $1", opportunity),
    }

    statement, identity = commands[parent]
    await connection.execute(statement, identity)

    assert (
        await connection.fetchval(
            "SELECT count(*) FROM cv_adaptations WHERE id = $1",
            adaptation,
        )
        == 0
    )

    assert (
        await connection.fetchval(
            "SELECT count(*) FROM cv_suggestions WHERE adaptation_id = $1",
            adaptation,
        )
        == 0
    )


async def test_migration_round_trip(connection):
    transaction = connection.transaction()
    await transaction.start()

    try:
        await connection.execute(
            (MIGRATIONS / "cv_adaptations.down.sql").read_text(encoding="utf-8")
        )

        assert await connection.fetchval("SELECT to_regclass('cv_adaptations')") is None

        assert await connection.fetchval("SELECT to_regclass('cv_suggestions')") is None

        await connection.execute((MIGRATIONS / "cv_adaptations.up.sql").read_text(encoding="utf-8"))

        assert await connection.fetchval("SELECT to_regclass('cv_adaptations') IS NOT NULL")

        assert await connection.fetchval("SELECT to_regclass('cv_suggestions') IS NOT NULL")

    finally:
        await transaction.rollback()
