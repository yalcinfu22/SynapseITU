"""``python -m app.catalogue.unmapped`` on PostgreSQL: it reads the three places and writes nothing."""

import asyncio
import json
from datetime import UTC, datetime
from uuid import uuid4

from postgres import add_user, drop_database, new_database, query, requires_postgres, url

from app.catalogue import unmapped as command

pytestmark = requires_postgres


def test_the_command_reads_the_profiles_and_the_requirements_and_changes_nothing(
    monkeypatch, capsys
):
    name = new_database()
    try:
        institution, opportunity = uuid4(), uuid4()
        query(name, "INSERT INTO institutions (id, name) VALUES ($1, 'ITU')", institution)
        for skills, interests in ((["React", "Welding"], ["Chess"]), (["welding"], [])):
            add_user(name, student := uuid4(), "student")
            query(
                name,
                "INSERT INTO student_profiles (user_id, skills, interests) "
                "VALUES ($1, $2::jsonb, $3::jsonb)",
                student,
                json.dumps(skills),
                json.dumps(interests),
            )
        query(
            name,
            "INSERT INTO opportunities (id, institution_id, title, description, deadline, "
            "status, created_at, published_at) VALUES ($1, $2, 'T', 'd', $3, 'open', $3, $3)",
            opportunity,
            institution,
            datetime(2026, 12, 31, tzinfo=UTC),
        )
        for position, (rule_type, threshold) in enumerate(
            (
                ("skill", {"skill": "Welding"}),
                ("skill", {"skill": "ReactJS"}),
                ("grade", {"min": 3}),
            )
        ):
            query(
                name,
                "INSERT INTO opportunity_requirements (id, opportunity_id, position, rule_type, "
                "threshold, must_have, weight) VALUES ($1, $2, $3, $4, $5::jsonb, true, 1)",
                uuid4(),
                opportunity,
                position,
                rule_type,
                json.dumps(threshold),
            )
        monkeypatch.setenv("DATABASE_URL", url(name))
        monkeypatch.setattr("sys.argv", ["unmapped"])
        command.main()

        lines = capsys.readouterr().out.strip().splitlines()
        assert [line.split() for line in lines[1:]] == [
            ["skill", "2", "1", "Welding"],
            ["interest", "1", "0", "Chess"],
        ]
        assert str(opportunity) not in " ".join(lines)
        counts = query(
            name,
            "SELECT (SELECT count(*) FROM student_profiles) AS profiles, "
            "(SELECT count(*) FROM opportunity_requirements) AS requirements",
        )[0]
        assert (counts["profiles"], counts["requirements"]) == (2, 3)
    finally:
        drop_database(name)


def test_the_command_reads_in_a_read_only_transaction(monkeypatch):
    name = new_database()
    engine = command.create_engine(url(name))
    real = command.text
    # The first read of the command asks the transaction instead: it must be read only.
    probe = "SELECT current_setting('transaction_read_only')"
    monkeypatch.setattr(
        command,
        "text",
        lambda sql: real(probe if "jsonb_array_elements_text(skills)" in sql else sql),
    )
    try:
        texts = asyncio.run(command.read(command.Database(engine)))
        assert texts.profile_skills == ["on"]
    finally:
        asyncio.run(engine.dispose())
        drop_database(name)
