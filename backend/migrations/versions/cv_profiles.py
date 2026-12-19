"""Persist cv profiles after admin_settings."""

from pathlib import Path

from migrations.sql import execute_script

revision = "cv_profiles"
down_revision = "admin_settings"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "cv_profiles.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "cv_profiles.down.sql")
