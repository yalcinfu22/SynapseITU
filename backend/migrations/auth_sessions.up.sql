-- Sessions and one-time credentials of the authentication module (WBS-1.1, #133).
CREATE TABLE auth_sessions (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    access_jti uuid NOT NULL UNIQUE,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    UNIQUE (id, user_id)
);
CREATE INDEX auth_sessions_user_idx ON auth_sessions (user_id);

CREATE TABLE auth_tokens (
    digest text PRIMARY KEY CHECK (digest ~ '^[0-9a-f]{64}$'),
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    purpose text NOT NULL CHECK (purpose IN ('refresh', 'verify', 'reset')),
    issued_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL,
    consumed_at timestamptz,
    revoked_at timestamptz,
    refresh_family_id uuid,
    CHECK ((purpose = 'refresh') = (refresh_family_id IS NOT NULL)),
    FOREIGN KEY (refresh_family_id, user_id) REFERENCES auth_sessions (id, user_id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX auth_tokens_one_current_refresh ON auth_tokens (refresh_family_id)
    WHERE purpose = 'refresh' AND consumed_at IS NULL AND revoked_at IS NULL;
CREATE INDEX auth_tokens_user_idx ON auth_tokens (user_id);
