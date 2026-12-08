-- WBS-3.1: Remove private CV persistence.
--
-- Refuse to discard existing CV metadata or unresolved file
-- recovery records. Files must be removed through the
-- application lifecycle before downgrading a populated schema.

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM cv_documents)
        OR EXISTS (SELECT 1 FROM cv_file_intents)
    THEN
        RAISE EXCEPTION
            'Cannot downgrade CV persistence while private documents or recovery records remain.';
    END IF;
END;
$$;


DROP TRIGGER cv_documents_enqueue_retired_file
    ON cv_documents;

DROP FUNCTION enqueue_retired_cv_file();

DROP TABLE cv_summaries;

DROP TABLE cv_documents;

DROP TABLE cv_file_intents;