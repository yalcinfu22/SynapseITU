ALTER TABLE notification_preferences DROP COLUMN email_enabled;
DELETE FROM outbox_events WHERE topic IN ('application.submitted','notification.email');
ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_topic_check;
ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_topic_check CHECK (topic IN
    ('application.status_changed','board.answer_created','interest.changed',
     'deadline.approaching','moderation.outcome','boost.settled',
     'auth.verification_requested','auth.reset_requested','university_import.failed'));
