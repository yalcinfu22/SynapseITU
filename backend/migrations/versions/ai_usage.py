"""Store the usage records of AI calls for the admin dashboard (#231)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "ai_usage"
down_revision = "cv_adaptations"
branch_labels = None
depends_on = None

MIGRATIONS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(MIGRATIONS / "ai_usage.up.sql")


def downgrade() -> None:
    execute_script(MIGRATIONS / "ai_usage.down.sql")
