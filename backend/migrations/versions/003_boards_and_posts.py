"""Questions & Discussions boards and posts (WBS-9.1)."""

from pathlib import Path

from migrations.sql import execute_script

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "003_boards_and_posts.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "003_boards_and_posts.down.sql")
