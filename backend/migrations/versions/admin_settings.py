"""Persist admin settings after 009."""

from pathlib import Path

from migrations.sql import execute_script

revision = "admin_settings"
down_revision = "012"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "admin-settings-audit.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "admin-settings-audit.down.sql")
