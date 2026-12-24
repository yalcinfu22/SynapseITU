"""Release an AI allowance reservation of a run that stopped, after a lease of 15 minutes."""

from pathlib import Path

from migrations.sql import execute_script

revision = "allowance_reservation_lease"
down_revision = "ai_usage"
branch_labels = None
depends_on = None

MIGRATIONS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(MIGRATIONS / "allowance_reservation_lease.up.sql")


def downgrade() -> None:
    execute_script(MIGRATIONS / "allowance_reservation_lease.down.sql")
