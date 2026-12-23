"""Add the durable password recovery delivery jobs (WBS-1.1)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "password_reset_jobs"
down_revision = "cv_summary_jobs"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "password_reset_jobs.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "password_reset_jobs.down.sql")
