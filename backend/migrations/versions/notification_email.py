"""Notify both sides of a submission and send an e-mail copy of each notice."""

from pathlib import Path

from migrations.sql import execute_script

revision = "notification_email"
down_revision = "chat_conversations"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "notification_email.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "notification_email.down.sql")
