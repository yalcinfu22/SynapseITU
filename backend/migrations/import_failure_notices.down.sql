DROP TRIGGER import_failure_notices ON import_runs;
DROP FUNCTION enqueue_import_failure_notices();
DELETE FROM outbox_events WHERE topic = 'university_import.failed';
DELETE FROM notification_receipts WHERE event_key LIKE 'university-import-failed:%';
DELETE FROM notification_preferences WHERE event_type = 'university_import_failures';
ALTER TABLE notification_preferences DROP CONSTRAINT notification_preferences_event_type_check;
ALTER TABLE notification_preferences ADD CONSTRAINT notification_preferences_event_type_check CHECK
    (event_type IN ('answers','application_status','deadlines','interest_requests',
     'moderation_outcomes','question_boosts'));
ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_topic_check;
ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_topic_check CHECK (topic IN
    ('application.status_changed','board.answer_created','interest.changed','deadline.approaching',
     'moderation.outcome','boost.settled','auth.verification_requested','auth.reset_requested'));
