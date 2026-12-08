-- WBS-9.1, part 2: votes, accepted answers, member labels and reports (FR-48 to FR-51).
-- Applies after 003. Schema: docs/database-design (WBS-14.7), community and moderation.

-- One vote per post and voter; a second vote changes or withdraws it (FR-48).
CREATE TABLE post_votes (
    post_id uuid NOT NULL REFERENCES posts (id) ON DELETE CASCADE,
    voter_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    value smallint NOT NULL CONSTRAINT post_votes_value_valid CHECK (value IN (-1, 1)),
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (post_id, voter_id)
);
CREATE INDEX post_votes_voter_idx ON post_votes (voter_id);

-- At most one accepted answer per question; the answer must be a reply to that question
-- (data contract: FK (answer_id, question_id) references posts (id, parent_id)).
CREATE TABLE accepted_answers (
    question_id uuid PRIMARY KEY REFERENCES posts (id) ON DELETE CASCADE,
    answer_id uuid NOT NULL CONSTRAINT accepted_answers_answer_unique UNIQUE,
    accepted_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT accepted_answers_answer_replies_to_question FOREIGN KEY (answer_id, question_id)
        REFERENCES posts (id, parent_id) ON DELETE CASCADE
);

-- Current or former members of an institution or an opportunity: the member label (FR-50).
CREATE TABLE memberships (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    institution_id uuid REFERENCES institutions (id) ON DELETE RESTRICT,
    opportunity_id uuid REFERENCES opportunities (id) ON DELETE RESTRICT,
    start_date date NOT NULL,
    end_date date,
    CONSTRAINT memberships_one_target
        CHECK ((institution_id IS NULL) <> (opportunity_id IS NULL)),
    CONSTRAINT memberships_dates CHECK (end_date IS NULL OR end_date >= start_date)
);
CREATE INDEX memberships_user_idx ON memberships (user_id);
CREATE INDEX memberships_institution_idx ON memberships (institution_id)
    WHERE institution_id IS NOT NULL;
CREATE INDEX memberships_opportunity_idx ON memberships (opportunity_id)
    WHERE opportunity_id IS NOT NULL;

-- Reports for the admin queue (FR-51, FR-11). A deleted reporter or target leaves the report
-- with NULL there, so moderation history stays (data contract, deletion).
CREATE TABLE reports (
    id uuid PRIMARY KEY,
    reporter_id uuid REFERENCES users (id) ON DELETE SET NULL,
    post_id uuid REFERENCES posts (id) ON DELETE SET NULL,
    target_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    reason text NOT NULL CONSTRAINT reports_reason_nonblank CHECK (reason ~ '[^[:space:]]'),
    status text NOT NULL DEFAULT 'open'
        CONSTRAINT reports_status_valid CHECK (status IN ('open', 'resolved', 'dismissed')),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    resolved_at timestamptz,
    -- At most one target. A report is created with its target (the service checks it). When
    -- that post or user is deleted, the target becomes NULL and the report stays for the
    -- moderation history, also while it is open (data contract, deletion; review of #71).
    CONSTRAINT reports_at_most_one_target CHECK (post_id IS NULL OR target_user_id IS NULL),
    CONSTRAINT reports_resolved_time CHECK ((status = 'open') = (resolved_at IS NULL))
);
-- One open report per reporter and target (FR-51: "already reported").
CREATE UNIQUE INDEX reports_one_open_per_reporter_post
    ON reports (reporter_id, post_id) WHERE status = 'open' AND post_id IS NOT NULL;
CREATE UNIQUE INDEX reports_one_open_per_reporter_user
    ON reports (reporter_id, target_user_id) WHERE status = 'open' AND target_user_id IS NOT NULL;
-- The admin queue: open reports, oldest first.
CREATE INDEX reports_open_queue_idx ON reports (created_at) WHERE status = 'open';
