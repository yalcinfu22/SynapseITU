CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE institutions (
    id uuid PRIMARY KEY,
    name text NOT NULL CONSTRAINT institutions_name_nonblank CHECK (name ~ '[^[:space:]]'),
    website text
);

CREATE TABLE institution_domains (
    domain text PRIMARY KEY,
    institution_id uuid NOT NULL REFERENCES institutions (id),
    CONSTRAINT institution_domains_normalized
        CHECK (domain <> '' AND domain = lower(domain) AND domain !~ '[[:space:]]')
);
CREATE INDEX institution_domains_institution_idx ON institution_domains (institution_id);

CREATE TABLE users (
    id uuid PRIMARY KEY,
    email text NOT NULL UNIQUE,
    name text NOT NULL CONSTRAINT users_name_nonblank CHECK (name ~ '[^[:space:]]'),
    password_hash text NOT NULL,
    role text NOT NULL CONSTRAINT users_role_valid CHECK (role IN ('student', 'owner', 'admin')),
    institution_id uuid REFERENCES institutions (id),
    verified_at timestamptz,
    suspended_at timestamptz,
    CONSTRAINT users_email_normalized
        CHECK (email <> '' AND email = lower(email) AND email !~ '[[:space:]]')
);
CREATE INDEX users_institution_idx ON users (institution_id);

CREATE TABLE student_profiles (
    user_id uuid PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    education jsonb NOT NULL DEFAULT '[]'::jsonb,
    skills jsonb NOT NULL DEFAULT '[]'::jsonb,
    projects jsonb NOT NULL DEFAULT '[]'::jsonb,
    interests jsonb NOT NULL DEFAULT '[]'::jsonb,
    preferences jsonb NOT NULL DEFAULT '{}'::jsonb,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT student_profiles_section_types CHECK (
        jsonb_typeof(education) = 'array'
        AND jsonb_typeof(skills) = 'array'
        AND jsonb_typeof(projects) = 'array'
        AND jsonb_typeof(interests) = 'array'
        AND jsonb_typeof(preferences) = 'object'
    )
);

CREATE TABLE opportunities (
    id uuid PRIMARY KEY,
    owner_id uuid REFERENCES users (id) ON DELETE SET NULL,
    institution_id uuid NOT NULL REFERENCES institutions (id),
    title text NOT NULL CONSTRAINT opportunities_title_nonblank CHECK (title ~ '[^[:space:]]'),
    description text NOT NULL,
    deadline timestamptz NOT NULL,
    status text NOT NULL DEFAULT 'draft'
        CONSTRAINT opportunities_status_valid CHECK (status IN ('draft', 'open', 'closed', 'archived')),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    search_document tsvector GENERATED ALWAYS AS (
        to_tsvector('simple'::regconfig, title || ' ' || description)
    ) STORED
);
CREATE INDEX opportunities_owner_idx ON opportunities (owner_id);
CREATE INDEX opportunities_institution_idx ON opportunities (institution_id);
CREATE INDEX opportunities_search_idx ON opportunities USING gin (search_document);

CREATE TABLE opportunity_embeddings (
    opportunity_id uuid NOT NULL REFERENCES opportunities (id) ON DELETE CASCADE,
    embedding_model text NOT NULL
        CONSTRAINT opportunity_embeddings_model_nonblank CHECK (embedding_model ~ '[^[:space:]]'),
    content_hash text NOT NULL
        CONSTRAINT opportunity_embeddings_hash_nonblank CHECK (content_hash ~ '[^[:space:]]'),
    embedding vector(1024) NOT NULL,
    PRIMARY KEY (opportunity_id, embedding_model)
);
