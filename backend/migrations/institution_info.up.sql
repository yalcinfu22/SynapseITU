-- What students read about an institution on each of its opportunities: its type, city
-- and a short description (the website column exists since the baseline).
ALTER TABLE institutions
    ADD COLUMN kind text CONSTRAINT institutions_kind_known CHECK (kind IN (
        'university', 'hospital', 'private_company', 'state_institution',
        'research_center', 'ngo', 'other'
    )),
    ADD COLUMN city text CONSTRAINT institutions_city_length
        CHECK (char_length(city) BETWEEN 1 AND 80),
    ADD COLUMN about text CONSTRAINT institutions_about_length
        CHECK (char_length(about) BETWEEN 1 AND 1000);
CREATE INDEX institutions_kind_idx ON institutions (kind);
