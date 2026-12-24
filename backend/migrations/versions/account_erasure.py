"""Add account erasure log, file sidecar and outbox topic (FR-09)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "account_erasure"
down_revision = "cv_summary_highlights"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "account_erasure.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "account_erasure.down.sql")
