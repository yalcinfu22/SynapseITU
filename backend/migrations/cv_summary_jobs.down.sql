-- Do not discard durable retry history or active claim identities.

LOCK TABLE cv_summaries IN ACCESS EXCLUSIVE MODE;
LOCK TABLE cv_summary_dispatch_intents IN ACCESS EXCLUSIVE MODE;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM cv_summary_dispatch_intents) THEN
        RAISE EXCEPTION
            'Cannot downgrade CV summary jobs while dispatch receipts remain.';
    END IF;
    IF EXISTS (
        SELECT 1
        FROM cv_summaries
        WHERE attempt_count > 0
           OR claim_token IS NOT NULL
           OR lease_until IS NOT NULL
    ) THEN
        RAISE EXCEPTION
            'Cannot downgrade CV summary jobs while processing history remains.';
    END IF;
END;
$$;

DROP TABLE cv_summary_dispatch_intents;

DROP INDEX cv_summaries_pending_jobs_idx;

ALTER TABLE cv_summaries
    DROP CONSTRAINT cv_summaries_ready_not_claimed,
    DROP CONSTRAINT cv_summaries_claim_attempt_valid,
    DROP CONSTRAINT cv_summaries_lease_pair_valid,
    DROP CONSTRAINT cv_summaries_attempt_count_valid,
    DROP COLUMN lease_until,
    DROP COLUMN claim_token,
    DROP COLUMN next_attempt_at,
    DROP COLUMN attempt_count;