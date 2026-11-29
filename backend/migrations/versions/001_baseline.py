"""Track the reviewed PostgreSQL and pgvector baseline (WBS-14.3)."""

from pathlib import Path

from alembic import op
from sqlalchemy.schema import DDL

revision = "001"
down_revision = None
branch_labels = None
depends_on = None


def _run_sql(direction: str) -> None:
    path = Path(__file__).resolve().parents[1] / f"001_baseline.{direction}.sql"
    # Revision 001 contains only plain DDL, with no embedded semicolons.
    for statement in path.read_text(encoding="utf-8").split(";"):
        if statement := statement.strip():
            # DDL preserves PostgreSQL regex classes such as [:space:].
            op.execute(DDL(statement))


def upgrade() -> None:
    _run_sql("up")


def downgrade() -> None:
    _run_sql("down")
