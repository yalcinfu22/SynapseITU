import os
import subprocess
from functools import partial
from pathlib import Path
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Set SYNAPSEITU_TEST_POSTGRES=1 with the local Compose database running",
)

REPO_ROOT = Path(__file__).resolve().parents[3]
BASELINE_SQL = REPO_ROOT / "backend/migrations/001_baseline.up.sql"
TABLES_SQL = """
SELECT tablename FROM pg_tables
WHERE schemaname = 'public' AND tablename <> 'alembic_version'
ORDER BY tablename
"""
TABLES = [
    "institution_domains",
    "institutions",
    "opportunities",
    "opportunity_embeddings",
    "student_profiles",
    "users",
]
INSTITUTION_ID = "00000000-0000-0000-0000-000000000001"
USER_ID = "00000000-0000-0000-0000-000000000002"
OPPORTUNITY_ID = "00000000-0000-0000-0000-000000000003"


def psql(database, *args, check=True, sql_input=None):
    result = subprocess.run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "db",
            "sh",
            "-c",
            'exec psql -U "$POSTGRES_USER" "$@"',
            "psql",
            "-X",
            "-qAt",
            "-d",
            database,
            "-v",
            "ON_ERROR_STOP=1",
            "-v",
            "VERBOSITY=verbose",
            *args,
        ],
        cwd=REPO_ROOT,
        input=sql_input,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if check:
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()
    return result


def alembic(database, *args, baseline_override: Path | None = None):
    options = ["--rm", "-T", "--no-deps", "-e", f"POSTGRES_DB={database}"]
    if baseline_override is not None:
        options.extend(
            ["-v", f"{baseline_override}:/app/backend/migrations/001_baseline.up.sql:ro"]
        )
    result = subprocess.run(
        ["docker", "compose", "run", *options, "migrate", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture
def database_name():
    name = f"synapseitu_test_{uuid4().hex}"
    psql("postgres", "-c", f"CREATE DATABASE {name} TEMPLATE template0")
    try:
        yield name
    finally:
        psql("postgres", "-c", f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture
def database(database_name):
    return partial(psql, database_name)


@pytest.fixture
def migrated(database_name, database):
    alembic(database_name, "upgrade", "001")
    return database


def test_migration_creates_tables_and_pgvector(migrated):
    assert migrated("-c", TABLES_SQL).splitlines() == TABLES
    assert migrated("-c", "SELECT extversion FROM pg_extension WHERE extname = 'vector'")
    assert (
        migrated(
            "-c",
            """
        SELECT format_type(atttypid, atttypmod)
        FROM pg_attribute
        WHERE attrelid = 'opportunity_embeddings'::regclass AND attname = 'embedding'
        """,
        )
        == "vector(1024)"
    )


def test_migration_can_downgrade_and_upgrade(database_name, migrated):
    assert migrated("-c", "SELECT version_num FROM alembic_version") == "001"
    alembic(database_name, "downgrade", "base")
    assert migrated("-c", TABLES_SQL) == ""
    assert migrated("-c", "SELECT version_num FROM alembic_version") == ""

    alembic(database_name, "upgrade", "001")
    assert migrated("-c", TABLES_SQL).splitlines() == TABLES
    assert migrated("-c", "SELECT version_num FROM alembic_version") == "001"


def test_stamp_existing_sql_baseline_preserves_data(database_name, database):
    database("--single-transaction", "-f", "-", sql_input=BASELINE_SQL.read_text(encoding="utf-8"))
    database(
        "-c",
        f"INSERT INTO institutions (id, name) VALUES ('{INSTITUTION_ID}', 'Existing University')",
    )

    alembic(database_name, "stamp", "001")
    alembic(database_name, "upgrade", "001")

    assert database("-c", "SELECT version_num FROM alembic_version") == "001"
    assert database("-c", "SELECT name FROM institutions") == "Existing University"


def test_alembic_executes_script_with_semicolons_in_comments(database_name, database, tmp_path):
    script = tmp_path / BASELINE_SQL.name
    script.write_text(
        "-- This comment contains a semicolon; the following text is still a comment.\n"
        + BASELINE_SQL.read_text(encoding="utf-8")
        + f"\nINSERT INTO institutions (id, name) VALUES ('{INSTITUTION_ID}', 'Demo; University');\n",
        encoding="utf-8",
    )

    alembic(database_name, "upgrade", "001", baseline_override=script)

    assert database("-c", "SELECT version_num FROM alembic_version") == "001"
    assert database("-c", "SELECT name FROM institutions") == "Demo; University"


def test_full_text_search_and_embedding_storage(migrated):
    migrated(
        "-c",
        f"""
        INSERT INTO institutions (id, name) VALUES ('{INSTITUTION_ID}', 'Demo University');

        INSERT INTO opportunities (id, institution_id, title, description, deadline)
        VALUES ('{OPPORTUNITY_ID}', '{INSTITUTION_ID}', 'Wireless Research', 'Study SDR',
                '2027-06-01 00:00:00+00');

        INSERT INTO opportunity_embeddings (opportunity_id, embedding_model, content_hash, embedding)
        VALUES ('{OPPORTUNITY_ID}', 'test-model', 'test-content', array_fill(1::real, ARRAY[1024])::vector);
        """,
    )
    assert (
        migrated(
            "-c",
            """
        SELECT title FROM opportunities
        WHERE search_document @@ plainto_tsquery('simple', 'wireless SDR')
        """,
        )
        == "Wireless Research"
    )
    assert (
        migrated(
            "-c",
            "SELECT embedding_model, vector_dims(embedding) FROM opportunity_embeddings",
        )
        == "test-model|1024"
    )
    assert (
        migrated(
            "-c",
            """
        SELECT am.amname FROM pg_index i
        JOIN pg_class c ON c.oid = i.indexrelid
        JOIN pg_am am ON am.oid = c.relam
        WHERE i.indrelid = 'opportunities'::regclass AND c.relname = 'opportunities_search_idx'
        """,
        )
        == "gin"
    )
    wrong_dimension = migrated(
        "-c", "UPDATE opportunity_embeddings SET embedding = '[1,2,3]'::vector", check=False
    )
    assert wrong_dimension.returncode != 0
    assert "expected 1024 dimensions" in wrong_dimension.stderr


def test_user_and_profile_constraints(migrated):
    migrated(
        "-c",
        f"""
        INSERT INTO users (id, email, name, password_hash, role)
        VALUES ('{USER_ID}', 'student@example.test', 'Test Student', 'fixture-hash', 'student');
        INSERT INTO student_profiles (user_id) VALUES ('{USER_ID}');
        """,
    )
    assert migrated("-c", "SELECT education, preferences FROM student_profiles") == "[]|{}"

    duplicate = migrated(
        "-c",
        """
        INSERT INTO users (id, email, name, password_hash, role)
        VALUES (gen_random_uuid(), 'student@example.test', 'Duplicate', 'fixture-hash', 'student')
        """,
        check=False,
    )
    assert duplicate.returncode != 0
    assert "23505" in duplicate.stderr

    missing_user = migrated(
        "-c", "INSERT INTO student_profiles (user_id) VALUES (gen_random_uuid())", check=False
    )
    assert missing_user.returncode != 0
    assert "23503" in missing_user.stderr

    invalid_profile = migrated(
        "-c", "UPDATE student_profiles SET education = '{}'::jsonb", check=False
    )
    assert invalid_profile.returncode != 0
    assert "student_profiles_section_types" in invalid_profile.stderr
