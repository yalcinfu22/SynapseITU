"""Add the WBS-11.1 credit ledger, boosts and paid CV reservations."""

from pathlib import Path

from migrations.sql import execute_script

revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None

MIGRATIONS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(MIGRATIONS / "credit_ledger.up.sql")


def downgrade() -> None:
    execute_script(MIGRATIONS / "credit_ledger.down.sql")
