-- #231 (WBS-14.5): one row per LLM or embedding call of the backend, for the admin
-- dashboard of AI usage (FR-14, FR-15). Counts only: no user ID, prompt or answer (NFR-07).
CREATE TABLE ai_usage (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at timestamptz NOT NULL,
    feature text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('llm', 'embedding')),
    model text NOT NULL,
    prompt_tokens integer NOT NULL CHECK (prompt_tokens >= 0),
    completion_tokens integer NOT NULL CHECK (completion_tokens >= 0),
    attempts integer NOT NULL CHECK (attempts >= 0),
    seconds double precision NOT NULL CHECK (seconds >= 0),
    ok boolean NOT NULL
);
CREATE INDEX ai_usage_occurred_at_idx ON ai_usage (occurred_at);
