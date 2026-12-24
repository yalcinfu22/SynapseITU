"""The type, city and description of an institution."""

from pathlib import Path

from migrations.sql import execute_script

revision = "institution_info"
down_revision = "opportunity_details"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "institution_info.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "institution_info.down.sql")
