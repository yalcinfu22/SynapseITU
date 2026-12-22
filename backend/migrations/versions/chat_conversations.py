"""Persist private chatbot conversations after import_failure_notices."""

from pathlib import Path

from migrations.sql import execute_script

revision = "chat_conversations"
down_revision = "import_failure_notices"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "chat_conversations.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "chat_conversations.down.sql")
