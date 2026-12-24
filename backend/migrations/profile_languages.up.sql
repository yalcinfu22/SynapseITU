-- The languages of a student profile, each with a CEFR level: what a language requirement
-- checks (WBS-7.1). The application validates the entries (app/profiles/models.py).
ALTER TABLE student_profiles
    ADD COLUMN languages jsonb NOT NULL DEFAULT '[]'::jsonb
        CONSTRAINT student_profiles_languages_array CHECK (jsonb_typeof(languages) = 'array');
