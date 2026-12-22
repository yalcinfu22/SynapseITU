"""Queue administrator notices for failed university imports (UC-18)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "import_failure_notices"
down_revision = "allowance_reservation_lease"
branch_labels = None
depends_on = None

SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "import_failure_notices.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "import_failure_notices.down.sql")
