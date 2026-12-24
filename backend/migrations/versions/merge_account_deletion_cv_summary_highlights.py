"""Merge the account-erasure and CV-summary migration branches."""

revision = "merge_account_deletion_cv_summary_highlights"
down_revision = ("account_deletion_confirmation", "cv_summary_highlights")
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Both parent revisions have already applied their schema changes."""


def downgrade() -> None:
    """The parent revisions own their respective downgrade operations."""
