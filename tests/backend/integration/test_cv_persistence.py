"""PostgreSQL private CV schema and deletion invariants (WBS-3.1)."""

import os
from functools import partial
from pathlib import Path
from uuid import uuid4

import pytest
from test_database_baseline import psql

pytestmark = pytest.mark.skipif(
    os.environ.get("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Set SYNAPSEITU_TEST_POSTGRES=1 with Compose running",
)

REPO_ROOT = Path(__file__).resolve().parents[3]

MIGRATIONS = REPO_ROOT / "backend" / "migrations"

BASELINE = MIGRATIONS / "001_baseline.up.sql"

CV_UP = MIGRATIONS / "cv_profiles.up.sql"
CV_DOWN = MIGRATIONS / "cv_profiles.down.sql"

USER_ID = "00000000-0000-0000-0000-000000000011"

DOCUMENT_ID = "00000000-0000-0000-0000-000000000012"

STORAGE_KEY = "00000000-0000-0000-0000-000000000013"

CONSENT_VERSION = "a" * 64

READY_SUMMARY = '{"skills":["Python"],"interests":["Computer engineering"]}'


@pytest.fixture
def cv_database():
    """Create a disposable database with the CV schema installed."""

    name = f"synapseitu_test_{uuid4().hex}"

    psql(
        "postgres",
        "-c",
        f"CREATE DATABASE {name} TEMPLATE template0",
    )

    database = partial(psql, name)

    try:
        database(
            "--single-transaction",
            "-f",
            "-",
            sql_input=BASELINE.read_text(encoding="utf-8"),
        )

        database(
            "--single-transaction",
            "-f",
            "-",
            sql_input=CV_UP.read_text(encoding="utf-8"),
        )

        yield database

    finally:
        psql(
            "postgres",
            "-c",
            f"DROP DATABASE {name} WITH (FORCE)",
        )


def seed_student(database):
    """Insert a verified fictional student and empty profile."""

    database(
        "-c",
        f"""
        INSERT INTO users (
            id,
            email,
            name,
            password_hash,
            role,
            verified_at
        )
        VALUES (
            '{USER_ID}',
            'cv-student@example.test',
            'Synthetic Student',
            'fixture-hash',
            'student',
            CURRENT_TIMESTAMP
        );

        INSERT INTO student_profiles (user_id)
        VALUES ('{USER_ID}');
        """,
    )


@pytest.fixture
def seeded(cv_database):
    """Install one private CV and its pending summary."""

    seed_student(cv_database)

    cv_database(
        "-c",
        f"""
        INSERT INTO cv_documents (
            id,
            user_id,
            storage_key,
            size_bytes,
            consent_version,
            consented_at,
            uploaded_at
        )
        VALUES (
            '{DOCUMENT_ID}',
            '{USER_ID}',
            '{STORAGE_KEY}',
            1024,
            '{CONSENT_VERSION}',
            '2026-12-08 12:00:00+00',
            '2026-12-08 12:00:05+00'
        );

        INSERT INTO cv_summaries (cv_document_id)
        VALUES ('{DOCUMENT_ID}');
        """,
    )

    return cv_database


def assert_constraint_failure(database, statement, sqlstate="23514"):
    result = database(
        "-c",
        statement,
        check=False,
    )

    assert result.returncode != 0
    assert sqlstate in result.stderr


def test_cv_schema_creates_required_tables(cv_database):
    result = cv_database(
        "-c",
        """
        SELECT tablename
        FROM pg_tables
        WHERE schemaname = 'public'
          AND tablename LIKE 'cv_%'
        ORDER BY tablename
        """,
    )

    assert result.splitlines() == [
        "cv_documents",
        "cv_file_intents",
        "cv_summaries",
    ]


@pytest.mark.parametrize(
    "assignment",
    [
        "size_bytes = 0",
        "size_bytes = -1",
        "size_bytes = 10000001",
        "consent_version = repeat('A', 64)",
        "storage_key = id",
        "uploaded_at = consented_at - interval '1 second'",
    ],
)
def test_document_constraints_reject_invalid_metadata(
    seeded,
    assignment,
):
    assert_constraint_failure(
        seeded,
        f"UPDATE cv_documents SET {assignment}",
    )

    assert (
        seeded(
            "-c",
            "SELECT count(*) FROM cv_documents",
        )
        == "1"
    )


def test_student_cannot_have_multiple_current_documents(seeded):
    assert_constraint_failure(
        seeded,
        """
        INSERT INTO cv_documents (
            id,
            user_id,
            storage_key,
            size_bytes,
            consent_version,
            consented_at,
            uploaded_at
        )
        SELECT
            gen_random_uuid(),
            user_id,
            gen_random_uuid(),
            size_bytes,
            consent_version,
            consented_at,
            uploaded_at
        FROM cv_documents
        """,
        sqlstate="23505",
    )


@pytest.mark.parametrize(
    ("status", "payload"),
    [
        ("pending", READY_SUMMARY),
        ("ready", None),
        ("unknown", None),
        ("ready", '{"skills":[]}'),
        (
            "ready",
            '{"skills":[],"interests":[],"name":"Private Name"}',
        ),
        ("ready", '{"skills":[42],"interests":[]}'),
        ("ready", '{"skills":"Python","interests":[]}'),
        ("ready", "[]"),
    ],
)
def test_summary_constraints_reject_invalid_states(
    seeded,
    status,
    payload,
):
    sql_payload = "NULL" if payload is None else f"'{payload}'::jsonb"

    assert_constraint_failure(
        seeded,
        f"""
        UPDATE cv_summaries
        SET status = '{status}',
            summary = {sql_payload}
        """,
    )

    assert (
        seeded(
            "-c",
            """
        SELECT status
        FROM cv_summaries
        WHERE summary IS NULL
        """,
        )
        == "pending"
    )


def test_ready_summary_accepts_empty_skill_and_interest_lists(
    seeded,
):
    seeded(
        "-c",
        """
        UPDATE cv_summaries
        SET status = 'ready',
            summary = '{"skills":[],"interests":[]}'::jsonb
        """,
    )

    assert (
        seeded(
            "-c",
            """
        SELECT count(*)
        FROM cv_summaries
        WHERE status = 'ready'
          AND summary = '{"skills":[],"interests":[]}'::jsonb
        """,
        )
        == "1"
    )


@pytest.mark.parametrize(
    ("purpose", "attempts"),
    [
        ("unknown", 0),
        ("staged_upload", -1),
        ("retired_document", 5),
    ],
)
def test_file_intent_constraints(
    cv_database,
    purpose,
    attempts,
):
    assert_constraint_failure(
        cv_database,
        f"""
        INSERT INTO cv_file_intents (
            storage_key,
            owner_id,
            purpose,
            due_at,
            failed_attempts
        )
        VALUES (
            gen_random_uuid(),
            gen_random_uuid(),
            '{purpose}',
            CURRENT_TIMESTAMP,
            {attempts}
        )
        """,
    )


@pytest.mark.parametrize(
    "delete_account",
    [
        False,
        True,
    ],
)
def test_document_deletion_removes_summary_and_preserves_cleanup(
    seeded,
    delete_account,
):
    seeded(
        "-c",
        f"""
        UPDATE cv_summaries
        SET status = 'ready',
            summary = '{READY_SUMMARY}'::jsonb
        """,
    )

    if delete_account:
        seeded(
            "-c",
            f"DELETE FROM users WHERE id = '{USER_ID}'",
        )

    else:
        seeded(
            "-c",
            f"DELETE FROM cv_documents WHERE id = '{DOCUMENT_ID}'",
        )

    assert (
        seeded(
            "-c",
            "SELECT count(*) FROM cv_documents",
        )
        == "0"
    )

    assert (
        seeded(
            "-c",
            "SELECT count(*) FROM cv_summaries",
        )
        == "0"
    )

    assert (
        seeded(
            "-c",
            """
        SELECT storage_key, owner_id, purpose, failed_attempts
        FROM cv_file_intents
        """,
        )
        == f"{STORAGE_KEY}|{USER_ID}|retired_document|0"
    )

    if delete_account:
        assert (
            seeded(
                "-c",
                "SELECT count(*) FROM student_profiles",
            )
            == "0"
        )

    # A stale job cannot recreate a deleted document's summary.
    assert_constraint_failure(
        seeded,
        f"""
        INSERT INTO cv_summaries (cv_document_id)
        VALUES ('{DOCUMENT_ID}')
        """,
        sqlstate="23503",
    )


def test_document_deletion_and_cleanup_intent_roll_back_together(
    seeded,
):
    seeded(
        "-c",
        f"""
        BEGIN;

        DELETE FROM cv_documents
        WHERE id = '{DOCUMENT_ID}';

        ROLLBACK;
        """,
    )

    assert (
        seeded(
            "-c",
            "SELECT count(*) FROM cv_documents",
        )
        == "1"
    )

    assert (
        seeded(
            "-c",
            "SELECT count(*) FROM cv_summaries",
        )
        == "1"
    )

    assert (
        seeded(
            "-c",
            "SELECT count(*) FROM cv_file_intents",
        )
        == "0"
    )


def test_duplicate_recovery_intent_prevents_document_deletion(
    seeded,
):
    seeded(
        "-c",
        f"""
        INSERT INTO cv_file_intents (
            storage_key,
            owner_id,
            purpose,
            due_at
        )
        VALUES (
            '{STORAGE_KEY}',
            '{USER_ID}',
            'staged_upload',
            CURRENT_TIMESTAMP
        )
        """,
    )

    assert_constraint_failure(
        seeded,
        f"DELETE FROM cv_documents WHERE id = '{DOCUMENT_ID}'",
        sqlstate="23505",
    )

    assert (
        seeded(
            "-c",
            "SELECT count(*) FROM cv_documents",
        )
        == "1"
    )

    assert (
        seeded(
            "-c",
            "SELECT count(*) FROM cv_summaries",
        )
        == "1"
    )

    assert (
        seeded(
            "-c",
            "SELECT purpose FROM cv_file_intents",
        )
        == "staged_upload"
    )


@pytest.mark.parametrize(
    "retire_document",
    [
        False,
        True,
    ],
)
def test_downgrade_rejects_private_data_or_pending_cleanup(
    seeded,
    retire_document,
):
    if retire_document:
        seeded(
            "-c",
            f"DELETE FROM cv_documents WHERE id = '{DOCUMENT_ID}'",
        )

    result = seeded(
        "--single-transaction",
        "-f",
        "-",
        sql_input=CV_DOWN.read_text(encoding="utf-8"),
        check=False,
    )

    assert result.returncode != 0
    assert "Cannot downgrade CV persistence" in result.stderr

    assert (
        seeded(
            "-c",
            "SELECT to_regclass('public.cv_file_intents')",
        )
        == "cv_file_intents"
    )


def test_empty_cv_schema_can_downgrade_and_upgrade(cv_database):
    seed_student(cv_database)

    cv_database(
        "--single-transaction",
        "-f",
        "-",
        sql_input=CV_DOWN.read_text(encoding="utf-8"),
    )

    assert (
        cv_database(
            "-c",
            """
        SELECT count(*)
        FROM pg_tables
        WHERE schemaname = 'public'
          AND tablename LIKE 'cv_%'
        """,
        )
        == "0"
    )

    assert (
        cv_database(
            "-c",
            "SELECT count(*) FROM student_profiles",
        )
        == "1"
    )

    cv_database(
        "--single-transaction",
        "-f",
        "-",
        sql_input=CV_UP.read_text(encoding="utf-8"),
    )

    assert (
        cv_database(
            "-c",
            """
        SELECT count(*)
        FROM pg_tables
        WHERE schemaname = 'public'
          AND tablename LIKE 'cv_%'
        """,
        )
        == "3"
    )

    assert (
        cv_database(
            "-c",
            "SELECT count(*) FROM student_profiles",
        )
        == "1"
    )


def test_recovery_intent_requires_owner(cv_database):
    assert_constraint_failure(
        cv_database,
        """
        INSERT INTO cv_file_intents (storage_key, purpose, due_at)
        VALUES (gen_random_uuid(), 'staged_upload', CURRENT_TIMESTAMP)
        """,
        sqlstate="23502",
    )
