"""Applications and their history (WBS-6.1)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "005_applications.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "005_applications.down.sql")
