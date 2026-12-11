-- WBS-3.1: Private CV documents, summaries and file recovery.

CREATE TABLE cv_documents (
    id uuid PRIMARY KEY,

    user_id uuid NOT NULL UNIQUE
        REFERENCES student_profiles (user_id)
        ON DELETE CASCADE,

    storage_key uuid NOT NULL UNIQUE,

    size_bytes integer NOT NULL,

    consent_version text NOT NULL,

    consented_at timestamptz NOT NULL,

    uploaded_at timestamptz NOT NULL,

    CONSTRAINT cv_documents_distinct_identity
        CHECK (id <> storage_key),

    CONSTRAINT cv_documents_size_valid
        CHECK (size_bytes BETWEEN 1 AND 10000000),

    CONSTRAINT cv_documents_consent_version_valid
        CHECK (consent_version ~ '^[0-9a-f]{64}$'),

    CONSTRAINT cv_documents_timestamp_order
        CHECK (uploaded_at >= consented_at)
);


CREATE TABLE cv_summaries (
    cv_document_id uuid PRIMARY KEY
        REFERENCES cv_documents (id)
        ON DELETE CASCADE,

    status text NOT NULL DEFAULT 'pending',

    summary jsonb,

    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT cv_summaries_status_valid
        CHECK (status IN ('pending', 'ready')),

    CONSTRAINT cv_summaries_state_valid
        CHECK (
            CASE
                WHEN status = 'pending'
                    THEN summary IS NULL

                WHEN status = 'ready'
                    THEN summary IS NOT NULL
                        AND jsonb_typeof(summary) = 'object'

                ELSE FALSE
            END
        ),

    CONSTRAINT cv_summaries_payload_valid
        CHECK (
            CASE
                WHEN summary IS NULL THEN TRUE

                WHEN jsonb_typeof(summary) <> 'object'
                    THEN FALSE

                ELSE
                    summary ?& ARRAY['skills', 'interests']
                    AND (
                        summary - ARRAY['skills', 'interests']
                    ) = '{}'::jsonb
                    AND jsonb_typeof(summary -> 'skills') = 'array'
                    AND jsonb_typeof(summary -> 'interests') = 'array'
                    AND NOT jsonb_path_exists(
                        summary,
                        '$.skills[*] ? (@.type() != "string")'
                    )
                    AND NOT jsonb_path_exists(
                        summary,
                        '$.interests[*] ? (@.type() != "string")'
                    )
            END
        )
);


-- Recovery records intentionally have no foreign key to users,
-- student_profiles or cv_documents.
--
-- The storage key and minimal owner correlation survive account deletion.

CREATE TABLE cv_file_intents (
    storage_key uuid PRIMARY KEY,

    -- Internal correlation only; no cascading account foreign key.
    owner_id uuid NOT NULL,

    purpose text NOT NULL,

    due_at timestamptz NOT NULL,

    failed_attempts integer NOT NULL DEFAULT 0,

    CONSTRAINT cv_file_intents_purpose_valid
        CHECK (
            purpose IN (
                'staged_upload',
                'retired_document'
            )
        ),

    CONSTRAINT cv_file_intents_attempts_valid
        CHECK (failed_attempts BETWEEN 0 AND 4)
);


CREATE INDEX cv_file_intents_owner_idx
    ON cv_file_intents (owner_id, storage_key);


CREATE INDEX cv_file_intents_due_idx
    ON cv_file_intents (due_at, storage_key)
    WHERE failed_attempts < 4;


-- Preserve the private storage identity whenever a document
-- is removed, including through account deletion cascades.
--
-- A duplicate intent is treated as a consistency failure.
-- PostgreSQL must roll back the document deletion rather than
-- silently discard or overwrite recovery information.

CREATE FUNCTION enqueue_retired_cv_file()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    INSERT INTO cv_file_intents (
        storage_key,
        owner_id,
        purpose,
        due_at,
        failed_attempts
    )
    VALUES (
        OLD.storage_key,
        OLD.user_id,
        'retired_document',
        clock_timestamp(),
        0
    );

    RETURN OLD;
END;
$$;


CREATE TRIGGER cv_documents_enqueue_retired_file
    AFTER DELETE ON cv_documents
    FOR EACH ROW
    EXECUTE FUNCTION enqueue_retired_cv_file();