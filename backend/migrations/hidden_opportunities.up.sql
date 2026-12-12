-- The "not interested" marks of the students (issue #139).
-- A mark is personal data of the student. It goes away with the account (FR-09)
-- and with the opportunity.
CREATE TABLE hidden_opportunities (
    student_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    opportunity_id uuid NOT NULL REFERENCES opportunities (id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (student_id, opportunity_id)
);
-- The primary key serves the read by student. The cascade from an opportunity needs its own index.
CREATE INDEX hidden_opportunities_opportunity_idx ON hidden_opportunities (opportunity_id);
