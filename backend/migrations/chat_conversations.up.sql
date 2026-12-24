-- WBS-10.3: private conversations and idempotent successful turns.
CREATE TABLE conversations (
    id uuid PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    run_counted boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX conversations_student_idx ON conversations(student_id);

CREATE TABLE chat_messages (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role text NOT NULL CHECK (role IN ('user', 'assistant')),
    text text NOT NULL,
    kind text CHECK (kind IN ('answer', 'clarify', 'not_in_data')),
    sources jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(sources) = 'array'),
    CHECK ((role = 'user' AND kind IS NULL) OR (role = 'assistant' AND kind IS NOT NULL))
);
CREATE INDEX chat_messages_conversation_idx ON chat_messages(conversation_id, id);

CREATE TABLE chat_turn_receipts (
    student_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    request_id uuid NOT NULL,
    requested_conversation uuid REFERENCES conversations(id) ON DELETE CASCADE,
    conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    question text NOT NULL,
    result jsonb NOT NULL,
    PRIMARY KEY (student_id, request_id)
);
