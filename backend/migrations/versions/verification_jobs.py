"""The delivery jobs of the verification e-mails (WBS-1.2)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "verification_jobs"
# It needs the token table of the revision before it (auth_sessions, WBS-1.1).
down_revision = "auth_sessions"
branch_labels = None
depends_on = None


SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "verification_jobs.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "verification_jobs.down.sql")
