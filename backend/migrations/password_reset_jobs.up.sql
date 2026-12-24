-- WBS-1.1: durable recovery intent, including indistinguishable requests for unknown users.
-- The nonce is not a bearer token; reconstruction requires the separate delivery key.
CREATE TABLE password_reset_jobs (
    nonce text PRIMARY KEY CHECK (nonce ~ '^[A-Za-z0-9_-]{43}$'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL DEFAULT (clock_timestamp() + interval '30 minutes'),
    available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 4),
    claim_id uuid
);
CREATE INDEX password_reset_jobs_due_idx ON password_reset_jobs (available_at);
CREATE INDEX password_reset_jobs_expiry_idx ON password_reset_jobs (expires_at);
