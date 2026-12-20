"""Persist private chatbot conversations after cv_summary_jobs."""

from pathlib import Path

from migrations.sql import execute_script

revision = "chat_conversations"
down_revision = "password_reset_jobs"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "chat_conversations.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "chat_conversations.down.sql")
