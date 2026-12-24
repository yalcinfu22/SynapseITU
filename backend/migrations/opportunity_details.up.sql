-- More about an opportunity: how and where the work happens, its stage, topics and contact.
-- Every column is optional, so existing opportunities stay valid.
ALTER TABLE opportunities
    ADD COLUMN work_time text
        CONSTRAINT opportunities_work_time_valid
        CHECK (work_time IN ('full_time', 'part_time', 'flexible')),
    ADD COLUMN location_type text
        CONSTRAINT opportunities_location_type_valid
        CHECK (location_type IN ('on_site', 'remote', 'hybrid')),
    ADD COLUMN city text
        CONSTRAINT opportunities_city_length CHECK (char_length(city) BETWEEN 1 AND 80),
    ADD COLUMN project_status text
        CONSTRAINT opportunities_project_status_valid
        CHECK (project_status IN ('planned', 'ongoing', 'completed')),
    ADD COLUMN tags text[] NOT NULL DEFAULT '{}'
        CONSTRAINT opportunities_tags_count CHECK (cardinality(tags) <= 10),
    -- {"name", "email", "phone", "url"}: what the owner chose to publish, all optional.
    ADD COLUMN contact jsonb
        CONSTRAINT opportunities_contact_object CHECK (jsonb_typeof(contact) = 'object');

-- Filters of the search (work time, location type, city).
CREATE INDEX opportunities_work_time_idx ON opportunities (work_time) WHERE work_time IS NOT NULL;
CREATE INDEX opportunities_location_idx ON opportunities (location_type, lower(city));
