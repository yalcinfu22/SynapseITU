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
    search_document tsvector GENERATED ALWAYS AS (
        to_tsvector('simple'::regconfig, name || ' ' || description)
    ) STORED,
    UNIQUE (source_id, record_type, external_id)
);
CREATE INDEX university_records_active_search_idx
    ON university_records USING gin (search_document)
    WHERE archived_at IS NULL;

CREATE TABLE university_record_links (
    from_record_id uuid NOT NULL REFERENCES university_records (id) ON DELETE CASCADE,
    relation text NOT NULL CHECK (relation IN ('position_lab', 'position_program')),
    to_record_id uuid NOT NULL REFERENCES university_records (id),
    PRIMARY KEY (from_record_id, relation)
);
CREATE INDEX university_record_links_target_idx ON university_record_links (to_record_id);

CREATE TABLE import_runs (
    id uuid PRIMARY KEY,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    outcome text NOT NULL CHECK (outcome IN ('running', 'succeeded', 'partial', 'failed'))
);

CREATE TABLE import_source_runs (
    run_id uuid NOT NULL REFERENCES import_runs (id),
    source_id uuid NOT NULL REFERENCES import_sources (id),
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    status text NOT NULL CHECK (status IN ('running', 'succeeded', 'partial', 'failed')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    records_seen integer NOT NULL DEFAULT 0 CHECK (records_seen >= 0),
    records_changed integer NOT NULL DEFAULT 0 CHECK (records_changed >= 0),
    records_archived integer NOT NULL DEFAULT 0 CHECK (records_archived >= 0),
    error_reason text,
    PRIMARY KEY (run_id, source_id)
);
