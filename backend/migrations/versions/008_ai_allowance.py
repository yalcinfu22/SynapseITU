"""Persist monthly AI allowance reservations and counters (WBS-11.1)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "008"
down_revision = "verification_jobs"
branch_labels = None
depends_on = None

MIGRATIONS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(MIGRATIONS / "credit_allowance.up.sql")


def downgrade() -> None:
    execute_script(MIGRATIONS / "credit_allowance.down.sql")
