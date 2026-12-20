"""Persist CV adaptations and durable execution claims."""

from pathlib import Path

from migrations.sql import execute_script

revision = "cv_adaptations"
down_revision = "password_reset_jobs"
branch_labels = None
depends_on = None

MIGRATIONS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(MIGRATIONS / "cv_adaptations.up.sql")


def downgrade() -> None:
    execute_script(MIGRATIONS / "cv_adaptations.down.sql")
