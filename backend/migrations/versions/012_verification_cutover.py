"""Guard the cutover from the already-merged legacy verification queue."""

from alembic import op

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Operators must stop writers/workers and drain the legacy queue first.
    # Do not silently abandon pending work or replay an uncertain SMTP submission.
    op.execute("LOCK TABLE verification_jobs IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM verification_jobs WHERE state = 'open') THEN
                RAISE EXCEPTION 'Drain legacy verification jobs before shared outbox cutover';
            END IF;
        END $$;
    """)


def downgrade() -> None:
    # The old worker cannot interpret shared claim or dispatch state.
    op.execute("LOCK TABLE outbox_events IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM outbox_events) THEN
                RAISE EXCEPTION 'Shared outbox contains events; an offline rollback plan is required';
            END IF;
        END $$;
    """)
