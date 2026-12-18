-- Review draft. Run after the identity baseline, outside the active migration chain.
CREATE TABLE outbox_events (
    event_key text PRIMARY KEY,
    topic text NOT NULL CHECK (topic IN ('application.status_changed','board.answer_created',
        'interest.changed','deadline.approaching','moderation.outcome','boost.settled',
        'auth.verification_requested','auth.reset_requested')),
    subject_id uuid REFERENCES users(id) ON DELETE SET NULL,
    fingerprint text NOT NULL,
    payload jsonb CHECK (jsonb_typeof(payload) = 'object'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    attempt_count smallint NOT NULL DEFAULT 0 CHECK (attempt_count BETWEEN 0 AND 4),
    claim_id uuid,
    dispatch_started boolean NOT NULL DEFAULT false,
    outcome text CHECK (outcome IN ('created','duplicate','disabled','recipient_unavailable',
        'handled','invalid_payload','exhausted','delivery_uncertain')),
    finished_at timestamptz,
    CHECK ((outcome IS NULL) = (finished_at IS NULL)),
    CHECK ((outcome IS NULL) = (payload IS NOT NULL)),
    CHECK (outcome IS NULL OR claim_id IS NULL)
);
CREATE INDEX outbox_ready ON outbox_events (topic, available_at, event_key) WHERE outcome IS NULL;

CREATE INDEX outbox_subject ON outbox_events (subject_id) WHERE subject_id IS NOT NULL;

-- The FK clears the subject on deletion. Remove its pending payload in the same statement.
CREATE FUNCTION scrub_deleted_outbox_subject() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.subject_id IS NOT NULL AND NEW.subject_id IS NULL AND NEW.outcome IS NULL THEN
        NEW.outcome := CASE WHEN OLD.dispatch_started THEN 'delivery_uncertain' ELSE 'recipient_unavailable' END;
        NEW.finished_at := clock_timestamp();
        NEW.payload := NULL;
        NEW.claim_id := NULL;
        NEW.dispatch_started := false;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER outbox_subject_erased BEFORE UPDATE OF subject_id ON outbox_events
FOR EACH ROW EXECUTE FUNCTION scrub_deleted_outbox_subject();

CREATE TABLE notification_preferences (
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_type text NOT NULL CHECK (event_type IN ('answers','application_status','deadlines',
        'interest_requests','moderation_outcomes','question_boosts')),
    enabled boolean NOT NULL,
    PRIMARY KEY (user_id, event_type)
);

CREATE TABLE notification_receipts (
    recipient_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_key text NOT NULL,
    outcome text NOT NULL CHECK (outcome IN ('created','disabled','recipient_unavailable')),
    PRIMARY KEY (recipient_id, event_key)
);
CREATE TABLE notifications (
    id uuid PRIMARY KEY,
    recipient_id uuid NOT NULL,
    event_key text NOT NULL,
    kind text NOT NULL,
    object_kind text NOT NULL,
    object_id uuid NOT NULL,
    created_at timestamptz NOT NULL,
    read_at timestamptz,
    UNIQUE (recipient_id, event_key),
    FOREIGN KEY (recipient_id, event_key) REFERENCES notification_receipts ON DELETE CASCADE
);
CREATE INDEX notification_page ON notifications (recipient_id, created_at DESC, id DESC);
CREATE INDEX notification_unread ON notifications (recipient_id) WHERE read_at IS NULL;
