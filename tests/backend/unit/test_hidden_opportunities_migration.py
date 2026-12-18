"""The migration of the hidden opportunities (issue #139; table for WBS-14.7)."""

import re
from io import StringIO
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

MIGRATIONS = Path(__file__).resolve().parents[3] / "backend" / "migrations"


def rendered(step: str) -> str:
    """The SQL that the revision sends, without comments and with single spaces."""
    script = ScriptDirectory(str(MIGRATIONS))
    module = script.get_revision("hidden_opportunities").module
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        getattr(module, step)()
    sql = re.sub(r"--[^\n]*", "", output.getvalue())
    return " ".join(sql.split())


def test_one_mark_for_each_pair_and_no_mark_outlives_the_student_or_the_opportunity():
    up = rendered("upgrade")

    assert up.count("CREATE TABLE") == 1 and "CREATE TABLE hidden_opportunities (" in up
    assert "student_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE" in up
    assert "opportunity_id uuid NOT NULL REFERENCES opportunities (id) ON DELETE CASCADE" in up
    assert "created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP" in up
    assert "PRIMARY KEY (student_id, opportunity_id)" in up
    assert rendered("downgrade") == "DROP TABLE hidden_opportunities;"

    # The two tables that the migration needs are in the baseline, and the chain has one head.
    baseline = (MIGRATIONS / "001_baseline.up.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE users (" in baseline and "CREATE TABLE opportunities (" in baseline
    script = ScriptDirectory(str(MIGRATIONS))
    assert script.get_heads() == ["hidden_opportunities"]
    # It follows the head of dev on the merge day: 002 (opportunity requirements, WBS-5.1).
    assert script.get_revision("hidden_opportunities").down_revision == "005"
