"""Shared outbox and in-app notification delivery (WBS-12.1)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "011"
down_revision = "hidden_opportunities"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "011_notification_delivery.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "011_notification_delivery.down.sql")
