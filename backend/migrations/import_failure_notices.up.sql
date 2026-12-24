-- UC-18: a failed/partial run is itself the authoritative event.
ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_topic_check;
ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_topic_check CHECK (topic IN
    ('application.status_changed','board.answer_created','interest.changed',
     'deadline.approaching','moderation.outcome','boost.settled',
     'auth.verification_requested','auth.reset_requested','university_import.failed'));
ALTER TABLE notification_preferences DROP CONSTRAINT notification_preferences_event_type_check;
ALTER TABLE notification_preferences ADD CONSTRAINT notification_preferences_event_type_check CHECK
    (event_type IN ('answers','application_status','deadlines','interest_requests',
     'moderation_outcomes','question_boosts','university_import_failures'));

-- The agent uses asyncpg, not the backend's SQLAlchemy session. A transactional
-- trigger keeps the report and notice intents atomic across both processes.
-- One run-level notice per active admin links to its existing authorized report.
CREATE FUNCTION enqueue_import_failure_notices() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.outcome = 'running' AND NEW.outcome IN ('partial', 'failed') THEN
        INSERT INTO outbox_events (event_key,topic,fingerprint,payload,subject_id)
        SELECT encode(sha256(convert_to(
                   'university_import.failed/' || recipient.id::text ||
                   '/university-import-failed:' || NEW.id::text, 'UTF8')), 'hex'),
               'university_import.failed',
               encode(sha256(convert_to(recipient.body, 'UTF8')), 'hex'),
               recipient.body::jsonb, recipient.id
        FROM (
            SELECT id, format('{"recipient_id":"%s","run_id":"%s"}',id,NEW.id) AS body
            FROM users WHERE role = 'admin' AND suspended_at IS NULL
            ORDER BY id FOR KEY SHARE
        ) recipient
        ON CONFLICT (event_key) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER import_failure_notices AFTER UPDATE OF outcome ON import_runs
    FOR EACH ROW EXECUTE FUNCTION enqueue_import_failure_notices();
