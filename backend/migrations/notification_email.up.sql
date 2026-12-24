-- Both sides of an application submission and an e-mail copy of each in-app notice.
ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_topic_check;
ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_topic_check CHECK (topic IN
    ('application.status_changed','application.submitted','board.answer_created',
     'interest.changed','deadline.approaching','moderation.outcome','boost.settled',
     'auth.verification_requested','auth.reset_requested','university_import.failed',
     'notification.email'));

-- The in-app switch stays in "enabled". An absent row means both are on.
ALTER TABLE notification_preferences
    ADD COLUMN email_enabled boolean NOT NULL DEFAULT true;
