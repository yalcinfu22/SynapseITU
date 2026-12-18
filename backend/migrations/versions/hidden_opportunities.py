"""Add the "not interested" marks of the students (issue #139)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "hidden_opportunities"
# The head of dev on the day of the merge: 003 (boards and posts, WBS-9.1).
down_revision = "003"
branch_labels = None
depends_on = None


MIGRATIONS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(MIGRATIONS / "hidden_opportunities.up.sql")


def downgrade() -> None:
    execute_script(MIGRATIONS / "hidden_opportunities.down.sql")
