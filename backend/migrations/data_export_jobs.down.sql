DELETE FROM notification_preferences WHERE event_type = 'data_exports';
ALTER TABLE notification_preferences DROP CONSTRAINT notification_preferences_event_type_check;
ALTER TABLE notification_preferences ADD CONSTRAINT notification_preferences_event_type_check CHECK
    (event_type IN ('answers','application_status','deadlines','interest_requests',
     'moderation_outcomes','question_boosts','university_import_failures'));
DELETE FROM outbox_events WHERE topic = 'data_export.finished';
ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_topic_check;
ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_topic_check CHECK (topic IN
    ('application.status_changed','application.submitted','board.answer_created',
     'interest.changed','deadline.approaching','moderation.outcome','boost.settled',
     'auth.verification_requested','auth.reset_requested','university_import.failed',
     'notification.email'));
DROP TABLE data_export_jobs;
