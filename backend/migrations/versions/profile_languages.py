"""Add the languages section of the student profile (FR-17, WBS-7.1 language requirements)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "profile_languages"
# The head of dev on the day of the change: the import failure notices.
down_revision = "import_failure_notices"
branch_labels = None
depends_on = None


MIGRATIONS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(MIGRATIONS / "profile_languages.up.sql")


def downgrade() -> None:
    execute_script(MIGRATIONS / "profile_languages.down.sql")
