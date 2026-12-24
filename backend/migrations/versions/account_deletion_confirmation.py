"""Add two-stage N-05 account deletion confirmation token purpose and jobs (FR-09)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "account_deletion_confirmation"
down_revision = "account_erasure"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "account_deletion_confirmation.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "account_deletion_confirmation.down.sql")
