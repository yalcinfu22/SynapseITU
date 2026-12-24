-- Rollback for unnumbered N-05 account deletion confirmation draft.
LOCK TABLE account_deletion_jobs, auth_tokens IN ACCESS EXCLUSIVE MODE;

DROP TABLE account_deletion_jobs;
DELETE FROM auth_tokens WHERE purpose = 'account_deletion';
ALTER TABLE auth_tokens DROP CONSTRAINT auth_tokens_purpose_check;
ALTER TABLE auth_tokens ADD CONSTRAINT auth_tokens_purpose_check
    CHECK (purpose IN ('refresh', 'verify', 'reset'));
