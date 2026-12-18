-- WBS-10.1: the knowledge search indexes the board posts (FR-52, NFR-10).
-- Schema: docs/database-design (WBS-14.7), search and retrieval.

-- Full-text search over a post. 'simple' because posts mix Turkish and English, as for
-- opportunities (WBS-14.7). PostgreSQL keeps the column up to date itself.
ALTER TABLE posts ADD COLUMN search_document tsvector GENERATED ALWAYS AS (
    to_tsvector('simple'::regconfig, coalesce(title, '') || ' ' || body)
) STORED;
CREATE INDEX posts_search_idx ON posts USING gin (search_document);

-- One vector per post and embedding model (model provenance, WBS-14.7). The content hash is
-- the hash of the indexed text: a post whose text has not changed is not embedded again.
-- No vector index yet: WBS-14.7 adds HNSW only after measuring representative data.
CREATE TABLE post_embeddings (
    post_id uuid NOT NULL REFERENCES posts (id) ON DELETE CASCADE,
    embedding_model text NOT NULL
        CONSTRAINT post_embeddings_model_nonblank CHECK (embedding_model ~ '[^[:space:]]'),
    content_hash text NOT NULL
        CONSTRAINT post_embeddings_hash_nonblank CHECK (content_hash ~ '[^[:space:]]'),
    embedding vector(1024) NOT NULL,
    embedded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (post_id, embedding_model)
);
