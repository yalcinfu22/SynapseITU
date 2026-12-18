-- WBS-9.1: Questions & Discussions boards and their posts (FR-46, FR-47, FR-50).
-- Applies after 002. Schema: docs/database-design (WBS-14.7), community and moderation.

-- One general board, one board for each institution and one for each published opportunity.
CREATE TABLE group_boards (
    id uuid PRIMARY KEY,
    scope text NOT NULL
        CONSTRAINT group_boards_scope_valid
            CHECK (scope IN ('general', 'institution', 'opportunity')),
    institution_id uuid REFERENCES institutions (id) ON DELETE RESTRICT,
    opportunity_id uuid REFERENCES opportunities (id) ON DELETE RESTRICT,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- Exactly the target of its scope.
    CONSTRAINT group_boards_scope_target CHECK (
        (scope = 'general' AND institution_id IS NULL AND opportunity_id IS NULL)
        OR (scope = 'institution' AND institution_id IS NOT NULL AND opportunity_id IS NULL)
        OR (scope = 'opportunity' AND opportunity_id IS NOT NULL AND institution_id IS NULL)
    )
);
CREATE UNIQUE INDEX group_boards_one_general ON group_boards ((true)) WHERE scope = 'general';
CREATE UNIQUE INDEX group_boards_one_per_institution
    ON group_boards (institution_id) WHERE scope = 'institution';
CREATE UNIQUE INDEX group_boards_one_per_opportunity
    ON group_boards (opportunity_id) WHERE scope = 'opportunity';

CREATE TABLE posts (
    id uuid PRIMARY KEY,
    board_id uuid NOT NULL REFERENCES group_boards (id) ON DELETE RESTRICT,
    -- NULL after the author's account is deleted: the post stays, anonymous (FR-09).
    author_id uuid REFERENCES users (id) ON DELETE SET NULL,
    -- The author's role when posting (FR-50). Kept on the post, so showing it does not read
    -- the users table of the Auth module (Design Spec, Section 2, R2).
    author_role text NOT NULL
        CONSTRAINT posts_author_role_valid CHECK (author_role IN ('student', 'owner', 'admin')),
    parent_id uuid,
    kind text NOT NULL
        CONSTRAINT posts_kind_valid CHECK (kind IN ('question', 'discussion', 'reply')),
    question_state text
        CONSTRAINT posts_question_state_valid CHECK (question_state IN ('open', 'closed')),
    title text,
    body text NOT NULL CONSTRAINT posts_body_nonblank CHECK (body ~ '[^[:space:]]'),
    visibility text NOT NULL DEFAULT 'visible'
        CONSTRAINT posts_visibility_valid CHECK (visibility IN ('visible', 'hidden', 'removed')),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- A reply belongs to its parent's board (data contract of WBS-14.7).
    CONSTRAINT posts_id_board_unique UNIQUE (id, board_id),
    CONSTRAINT posts_parent_same_board FOREIGN KEY (parent_id, board_id)
        REFERENCES posts (id, board_id) ON DELETE RESTRICT,
    -- For accepted answers (WBS-9.1, next migration): an answer replies to its question.
    CONSTRAINT posts_id_parent_unique UNIQUE (id, parent_id),
    CONSTRAINT posts_reply_has_parent CHECK ((kind = 'reply') = (parent_id IS NOT NULL)),
    -- IS NOT NULL is needed: a CHECK whose result is NULL lets the row through.
    CONSTRAINT posts_thread_has_title CHECK (
        (kind = 'reply' AND title IS NULL)
        OR (kind <> 'reply' AND title IS NOT NULL AND title ~ '[^[:space:]]')
    ),
    CONSTRAINT posts_question_has_state CHECK ((kind = 'question') = (question_state IS NOT NULL))
);
-- A board's threads, newest first; a thread's replies, oldest first.
CREATE INDEX posts_board_threads_idx ON posts (board_id, created_at DESC) WHERE parent_id IS NULL;
CREATE INDEX posts_replies_idx ON posts (parent_id, created_at) WHERE parent_id IS NOT NULL;
CREATE INDEX posts_author_idx ON posts (author_id);

-- The boards of what already exists.
INSERT INTO group_boards (id, scope) VALUES (gen_random_uuid(), 'general');
INSERT INTO group_boards (id, scope, institution_id)
    SELECT gen_random_uuid(), 'institution', id FROM institutions;
INSERT INTO group_boards (id, scope, opportunity_id)
    SELECT gen_random_uuid(), 'opportunity', id FROM opportunities WHERE published_at IS NOT NULL;
