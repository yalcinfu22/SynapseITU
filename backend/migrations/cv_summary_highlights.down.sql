-- Back to a summary with the two lists only.
--
-- The paragraph and the inferred interests of every summary are removed. The lists stay.

LOCK TABLE cv_summaries IN ACCESS EXCLUSIVE MODE;

ALTER TABLE cv_summaries
    DROP CONSTRAINT cv_summaries_payload_valid;

UPDATE cv_summaries
SET summary = summary - ARRAY['highlights', 'inferred_interests']
WHERE summary ?| ARRAY['highlights', 'inferred_interests'];

ALTER TABLE cv_summaries
    ADD CONSTRAINT cv_summaries_payload_valid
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
        );
