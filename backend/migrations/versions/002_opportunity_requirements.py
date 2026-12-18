"""Opportunity requirements and the first publication time (WBS-5.1, #50)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "002_opportunity_requirements.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "002_opportunity_requirements.down.sql")
