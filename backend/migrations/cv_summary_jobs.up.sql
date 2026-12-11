-- Durable CV summary processing state (FR-21, NFR-17, NFR-18).
--
-- Apply after cv_profiles.up.sql.
--
-- A claimed attempt consumes one unit of the background retry
-- budget, even if its worker crashes before recording a result.

ALTER TABLE cv_summaries
    ADD COLUMN attempt_count integer NOT NULL DEFAULT 0,
    ADD COLUMN next_attempt_at timestamptz NOT NULL
        DEFAULT clock_timestamp(),
    ADD COLUMN claim_token uuid,
    ADD COLUMN lease_until timestamptz,

    ADD CONSTRAINT cv_summaries_attempt_count_valid
        CHECK (
            attempt_count BETWEEN 0 AND 4
        ),

    ADD CONSTRAINT cv_summaries_lease_pair_valid
        CHECK (
            (claim_token IS NULL) = (lease_until IS NULL)
        ),

    ADD CONSTRAINT cv_summaries_claim_attempt_valid
        CHECK (
            claim_token IS NULL OR attempt_count > 0
        ),

    ADD CONSTRAINT cv_summaries_ready_not_claimed
        CHECK (
            status = 'pending' OR claim_token IS NULL
        );

CREATE INDEX cv_summaries_pending_jobs_idx
    ON cv_summaries (
        next_attempt_at,
        cv_document_id
    )
    WHERE status = 'pending'
      AND attempt_count < 4;

-- Minimal correlation for admitted requests with unresolved completion.
-- Never infer completion from lease expiration, account deletion or CV retirement.
CREATE TABLE cv_summary_dispatch_intents (
    dispatch_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL,
    cv_document_id uuid NOT NULL,
    claim_token uuid NOT NULL,
    admitted_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX cv_summary_dispatch_intents_owner_idx
    ON cv_summary_dispatch_intents (owner_id, cv_document_id);
