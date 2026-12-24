-- Lock in queue-before-sidecar order. A concurrent enqueue cannot add cleanup
-- work between the pending-work guard and DROP. Execute in one transaction.
LOCK TABLE outbox_events, account_erasure_files IN ACCESS EXCLUSIVE MODE;

-- Keep unresolved objects for manual reconciliation before rolling back this draft.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM account_erasure_files) THEN
        RAISE EXCEPTION 'Account file erasure still requires reconciliation';
    END IF;
END
$$;

DROP TABLE account_erasure_files;
DROP TABLE account_erasure_log;
DELETE FROM outbox_events WHERE topic = 'account.file_erasure';
ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_topic_check;
ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_topic_check
    CHECK (topic IN ('application.status_changed','board.answer_created','interest.changed',
                     'deadline.approaching','moderation.outcome','boost.settled',
                     'auth.verification_requested','auth.reset_requested',
                     'university_import.failed','application.submitted','notification.email',
                     'data_export.finished'));
