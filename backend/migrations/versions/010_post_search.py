"""The knowledge search index of the board posts (WBS-10.1).

It follows 007 (university catalogue, #63), the last revision in dev when it merged. The
credits revisions 008-009 (#88) come after it: their first one sets ``down_revision = "010"``,
so the chain stays linear.
"""

from pathlib import Path

from migrations.sql import execute_script

revision = "010"
down_revision = "007"
branch_labels = None
depends_on = None


SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "010_post_search.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "010_post_search.down.sql")
