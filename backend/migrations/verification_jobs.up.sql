-- The delivery jobs of the verification e-mails (WBS-1.2; the port Outbox of app/verification).
-- A job is written in the transaction that makes the account, and by a resend.
CREATE TABLE verification_jobs (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    -- open: to send; done: sent or no longer needed; manual: no retry left, an Admin decides.
    state text NOT NULL DEFAULT 'open'
        CONSTRAINT verification_jobs_state_valid CHECK (state IN ('open', 'done', 'manual')),
    attempts integer NOT NULL DEFAULT 0
        CONSTRAINT verification_jobs_attempts_nonnegative CHECK (attempts >= 0),
    retry_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX verification_jobs_due_idx ON verification_jobs (created_at) WHERE state = 'open';
CREATE INDEX verification_jobs_user_idx ON verification_jobs (user_id);
