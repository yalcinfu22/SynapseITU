CREATE TABLE import_sources (
    id uuid PRIMARY KEY,
    institution_id uuid NOT NULL REFERENCES institutions (id),
    source_key text NOT NULL UNIQUE,
    source_type text NOT NULL CHECK (source_type IN ('dummy_api', 'public_page')),
    base_url text NOT NULL,
    external_university_id text,
    enabled boolean NOT NULL DEFAULT true,
    last_success_at timestamptz,
    CHECK (source_type <> 'dummy_api' OR
           (external_university_id IS NOT NULL AND external_university_id ~ '[^[:space:]]'))
);
CREATE INDEX import_sources_institution_idx ON import_sources (institution_id);

CREATE TABLE university_records (
    id uuid PRIMARY KEY,
    source_id uuid NOT NULL REFERENCES import_sources (id),
    record_type text NOT NULL CHECK (record_type IN ('program', 'lab', 'position')),
    external_id text NOT NULL CHECK (external_id ~ '[^[:space:]]'),
    name text NOT NULL CHECK (name ~ '[^[:space:]]'),
    description text NOT NULL,
    source_url text NOT NULL,
    source_updated_at timestamptz,
    payload_hash text NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    archived_at timestamptz,
    UNIQUE (source_id, record_type, external_id)
);

CREATE TABLE university_record_links (
    from_record_id uuid NOT NULL REFERENCES university_records (id) ON DELETE CASCADE,
    relation text NOT NULL CHECK (relation IN ('position_lab', 'position_program')),
    to_record_id uuid NOT NULL REFERENCES university_records (id),
    PRIMARY KEY (from_record_id, relation)
);
CREATE INDEX university_record_links_target_idx ON university_record_links (to_record_id);
