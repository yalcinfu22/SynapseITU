"""The data export as a background job with a 24-hour private file (#253)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "data_export_jobs"
down_revision = "profile_languages"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "data_export_jobs.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "data_export_jobs.down.sql")
