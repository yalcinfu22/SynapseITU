-- Review draft (unnumbered). Two-stage N-05 account deletion confirmation.
-- Adds dedicated 'account_deletion' purpose to auth_tokens and a nonce-only
-- durable delivery queue mirroring password_reset_jobs.
ALTER TABLE auth_tokens DROP CONSTRAINT auth_tokens_purpose_check;
ALTER TABLE auth_tokens ADD CONSTRAINT auth_tokens_purpose_check
    CHECK (purpose IN ('refresh', 'verify', 'reset', 'account_deletion'));

-- Nonce-only durable delivery intent. Never stores email address, user ID,
-- or raw confirmation token.
CREATE TABLE account_deletion_jobs (
    nonce text PRIMARY KEY CHECK (nonce ~ '^[A-Za-z0-9_-]{43}$'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL DEFAULT (clock_timestamp() + interval '30 minutes'),
    available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 4),
    claim_id uuid
);
CREATE INDEX account_deletion_jobs_due_idx ON account_deletion_jobs (available_at);
CREATE INDEX account_deletion_jobs_expiry_idx ON account_deletion_jobs (expires_at);
