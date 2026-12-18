"""Add university sources, catalogue, and import run history (WBS-13.2)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None

MIGRATIONS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(MIGRATIONS / "007_university_catalogue.up.sql")


def downgrade() -> None:
    execute_script(MIGRATIONS / "007_university_catalogue.down.sql")
