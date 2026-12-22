"""Let a CV summary have a paragraph and inferred interests (FR-21)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "cv_summary_highlights"
down_revision = "allowance_reservation_lease"
branch_labels = None
depends_on = None

MIGRATIONS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(MIGRATIONS / "cv_summary_highlights.up.sql")


def downgrade() -> None:
    execute_script(MIGRATIONS / "cv_summary_highlights.down.sql")
