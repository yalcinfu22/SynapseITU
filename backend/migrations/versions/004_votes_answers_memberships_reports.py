"""Votes, accepted answers, memberships and reports (WBS-9.1, part 2)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "004_votes_answers_memberships_reports.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "004_votes_answers_memberships_reports.down.sql")
