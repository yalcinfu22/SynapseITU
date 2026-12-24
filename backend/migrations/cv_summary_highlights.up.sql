-- The paragraph and the inferred interests of a CV summary (FR-21).
--
-- Apply after cv_summary_jobs.up.sql.
--
-- A summary keeps its two lists. It can now have two more keys: "highlights" (a string of at
-- most 600 characters, or null) and "inferred_interests" (at most 8 strings). A row that was
-- stored before has neither key and stays valid: no row changes here.

ALTER TABLE cv_summaries
    DROP CONSTRAINT cv_summaries_payload_valid,

    ADD CONSTRAINT cv_summaries_payload_valid
        CHECK (
            CASE
                WHEN summary IS NULL THEN TRUE

                WHEN jsonb_typeof(summary) <> 'object'
                    THEN FALSE

                WHEN NOT summary ?& ARRAY['skills', 'interests']
                    THEN FALSE

                WHEN (
                    summary - ARRAY[
                        'skills', 'interests', 'highlights', 'inferred_interests'
                    ]
                ) <> '{}'::jsonb
                    THEN FALSE

                WHEN jsonb_typeof(summary -> 'skills') <> 'array'
                    OR jsonb_typeof(summary -> 'interests') <> 'array'
                    OR jsonb_typeof(
                        COALESCE(summary -> 'inferred_interests', '[]'::jsonb)
                    ) <> 'array'
                    OR jsonb_typeof(
                        COALESCE(summary -> 'highlights', 'null'::jsonb)
                    ) NOT IN ('string', 'null')
                    THEN FALSE

                ELSE
                    char_length(COALESCE(summary ->> 'highlights', '')) <= 600
                    AND jsonb_array_length(
                        COALESCE(summary -> 'inferred_interests', '[]'::jsonb)
                    ) <= 8
                    AND NOT jsonb_path_exists(
                        summary,
                        '$.skills[*] ? (@.type() != "string")'
                    )
                    AND NOT jsonb_path_exists(
                        summary,
                        '$.interests[*] ? (@.type() != "string")'
                    )
                    AND NOT jsonb_path_exists(
                        summary,
                        '$.inferred_interests[*] ? (@.type() != "string")'
                    )
            END
        );
