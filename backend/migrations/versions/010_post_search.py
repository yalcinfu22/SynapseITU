"""The knowledge search index of the board posts (WBS-10.1).

Revisions 007 (university catalogue, #63) and 008-009 (credits, #88) are in review. Whichever
of them reaches dev first comes first: when they merge before this one, set
``down_revision`` to the last of them ("009"), so the chain stays linear.
"""

from pathlib import Path

from migrations.sql import execute_script

revision = "010"
down_revision = "006"
branch_labels = None
depends_on = None


SCRIPTS = Path(__file__).resolve().parents[1]


def upgrade() -> None:
    execute_script(SCRIPTS / "010_post_search.up.sql")


def downgrade() -> None:
    execute_script(SCRIPTS / "010_post_search.down.sql")
