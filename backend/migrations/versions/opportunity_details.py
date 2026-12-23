"""Work time, location, project status, tags and contact of an opportunity."""

from pathlib import Path

from migrations.sql import execute_script

revision = "opportunity_details"
down_revision = "chat_conversations"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "opportunity_details.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "opportunity_details.down.sql")
