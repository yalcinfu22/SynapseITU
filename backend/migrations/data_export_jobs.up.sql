-- The data export as a background job (#253, phase two of #140). The finished zip stays in
-- its own row: private, read only through the owner's download route, and removed with the
-- account (ON DELETE CASCADE). The cleanup removes it 24 hours after it is ready.
CREATE TABLE data_export_jobs (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    state text NOT NULL DEFAULT 'preparing'
        CONSTRAINT data_export_jobs_state_known
        CHECK (state IN ('preparing', 'ready', 'failed', 'expired')),
    -- The lease of the outbox: a claim counts an attempt and holds the job until available_at.
    attempt_count smallint NOT NULL DEFAULT 0
        CONSTRAINT data_export_jobs_attempts CHECK (attempt_count BETWEEN 0 AND 3),
    claim_id uuid,
    available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at timestamptz,
    expires_at timestamptz,
    filename text,
    content bytea,
    CONSTRAINT data_export_jobs_file_when_ready CHECK (
        (state = 'ready') = (content IS NOT NULL)
        AND (state <> 'ready' OR (filename IS NOT NULL AND expires_at IS NOT NULL))
    ),
    CONSTRAINT data_export_jobs_claim_while_preparing CHECK (state = 'preparing' OR claim_id IS NULL)
);
CREATE INDEX data_export_jobs_of_user ON data_export_jobs (user_id, created_at DESC);
CREATE INDEX data_export_jobs_due ON data_export_jobs (available_at) WHERE state = 'preparing';
CREATE INDEX data_export_jobs_expiry ON data_export_jobs (expires_at) WHERE state = 'ready';

-- "Your data export is ready" (or failed): a notice through the shared outbox.
ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_topic_check;
ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_topic_check CHECK (topic IN
    ('application.status_changed','application.submitted','board.answer_created',
     'interest.changed','deadline.approaching','moderation.outcome','boost.settled',
     'auth.verification_requested','auth.reset_requested','university_import.failed',
     'notification.email','data_export.finished'));
ALTER TABLE notification_preferences DROP CONSTRAINT notification_preferences_event_type_check;
ALTER TABLE notification_preferences ADD CONSTRAINT notification_preferences_event_type_check CHECK
    (event_type IN ('answers','application_status','deadlines','interest_requests',
     'moderation_outcomes','question_boosts','university_import_failures','data_exports'));
