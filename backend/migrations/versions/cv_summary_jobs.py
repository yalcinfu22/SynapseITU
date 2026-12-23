"""Persist cv summary jobs after cv_profiles."""

from pathlib import Path

from migrations.sql import execute_script

revision = "cv_summary_jobs"
down_revision = "cv_profiles"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "cv_summary_jobs.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "cv_summary_jobs.down.sql")
