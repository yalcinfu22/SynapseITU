"""Track the reviewed PostgreSQL and pgvector baseline (WBS-14.3)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "001"
down_revision = None
branch_labels = None
depends_on = None


BASELINE = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(BASELINE / "001_baseline.up.sql")


def downgrade() -> None:
    execute_script(BASELINE / "001_baseline.down.sql")
