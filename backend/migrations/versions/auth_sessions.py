"""Sessions and one-time credentials of the authentication module (WBS-1.1, #133)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "auth_sessions"
# The knowledge-search migration is the current dev head.
down_revision = "010"
branch_labels = None
depends_on = None


SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "auth_sessions.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "auth_sessions.down.sql")
