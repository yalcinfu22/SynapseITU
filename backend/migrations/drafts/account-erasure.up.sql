-- Review draft. Reviewed against data_export_jobs; preserves all current outbox topics.
-- The rollback refuses to discard pending work.
ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_topic_check;
ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_topic_check
    CHECK (topic IN ('application.status_changed','board.answer_created','interest.changed',
                     'deadline.approaching','moderation.outcome','boost.settled',
                     'auth.verification_requested','auth.reset_requested',
                     'university_import.failed','application.submitted','notification.email',
                     'data_export.finished','account.file_erasure'));

-- No departing user ID, address, credential, storage path or provider URL.
CREATE TABLE account_erasure_log (
    id uuid PRIMARY KEY,
    occurred_at timestamptz NOT NULL
);

-- Keep the opaque target until confirmed absent, including after retry exhaustion.
CREATE TABLE account_erasure_files (
    event_key text PRIMARY KEY REFERENCES outbox_events(event_key) ON DELETE RESTRICT,
    object_id uuid UNIQUE NOT NULL
);
