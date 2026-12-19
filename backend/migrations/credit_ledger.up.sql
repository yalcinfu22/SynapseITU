CREATE TABLE credit_accounts (
    key text PRIMARY KEY,
    user_id uuid UNIQUE REFERENCES users (id) ON DELETE SET NULL,
    kind text NOT NULL CHECK (kind IN ('user', 'treasury', 'escrow')),
    balance bigint NOT NULL DEFAULT 0 CHECK (kind = 'treasury' OR balance >= 0),
    CHECK (kind = 'user' OR user_id IS NULL)
);

INSERT INTO credit_accounts (key, kind) VALUES ('treasury', 'treasury');

CREATE TABLE credit_transactions (
    event_key text PRIMARY KEY,
    kind text NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE credit_entries (
    event_key text REFERENCES credit_transactions (event_key),
    account_key text REFERENCES credit_accounts (key),
    amount bigint NOT NULL CHECK (amount <> 0),
    PRIMARY KEY (event_key, account_key)
);
CREATE INDEX credit_entries_account_idx ON credit_entries (account_key);

CREATE TABLE credit_reward_events (
    event_key text PRIMARY KEY,
    account_key text NOT NULL REFERENCES credit_accounts (key),
    kind text NOT NULL,
    amount integer NOT NULL CHECK (amount >= 0)
);

CREATE TABLE credit_question_boosts (
    question_id uuid PRIMARY KEY,
    asker_id uuid NOT NULL REFERENCES users (id),
    escrow_key text UNIQUE NOT NULL REFERENCES credit_accounts (key),
    closed boolean NOT NULL DEFAULT false,
    accepted_answer_id uuid
);

CREATE TABLE credit_cv_runs (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id),
    request_key text NOT NULL,
    quota_id uuid REFERENCES ai_allowance_reservations (id),
    escrow_key text UNIQUE REFERENCES credit_accounts (key),
    cost integer NOT NULL CHECK (cost >= 0),
    state text NOT NULL DEFAULT 'reserved' CHECK (state IN ('reserved', 'succeeded', 'failed')),
    UNIQUE (user_id, request_key),
    CHECK (
        (quota_id IS NOT NULL AND escrow_key IS NULL AND cost = 0)
        OR (quota_id IS NULL AND escrow_key IS NOT NULL AND cost > 0)
        OR (quota_id IS NULL AND escrow_key IS NULL AND cost = 0)
    )
);

CREATE TABLE credit_notification_outbox (
    event_key text PRIMARY KEY,
    recipient_id uuid NOT NULL REFERENCES users (id),
    question_id uuid NOT NULL,
    amount bigint NOT NULL CHECK (amount > 0),
    boost_payout_amount bigint NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    delivered_at timestamptz,
    CHECK (boost_payout_amount BETWEEN 0 AND amount)
);

CREATE FUNCTION assert_credit_entries_balanced() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM credit_entries
        WHERE event_key = NEW.event_key
        GROUP BY event_key
        HAVING count(*) = 2 AND sum(amount) = 0
    ) THEN
        RAISE EXCEPTION 'Credit transaction must contain two balanced entries'
            USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER credit_transactions_balanced
AFTER INSERT ON credit_transactions
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
EXECUTE FUNCTION assert_credit_entries_balanced();

CREATE CONSTRAINT TRIGGER credit_entries_balanced
AFTER INSERT ON credit_entries
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
EXECUTE FUNCTION assert_credit_entries_balanced();

CREATE FUNCTION reject_credit_history_changes() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Credit history is append-only' USING ERRCODE = '23514';
END;
$$;

CREATE TRIGGER credit_transactions_append_only
BEFORE UPDATE OR DELETE ON credit_transactions FOR EACH ROW
EXECUTE FUNCTION reject_credit_history_changes();

CREATE TRIGGER credit_entries_append_only
BEFORE UPDATE OR DELETE ON credit_entries FOR EACH ROW
EXECUTE FUNCTION reject_credit_history_changes();
