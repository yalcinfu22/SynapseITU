-- WBS-6.1: applications and their history (FR-30 to FR-32).
-- Applies after 004. Schema: docs/database-design (WBS-14.7), applications and history.

CREATE TABLE applications (
    id uuid PRIMARY KEY,
    opportunity_id uuid NOT NULL REFERENCES opportunities (id) ON DELETE RESTRICT,
    -- A departing student's private workflow records are deleted (data contract, deletion).
    student_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    status text NOT NULL DEFAULT 'submitted'
        CONSTRAINT applications_status_valid CHECK (
            status IN ('submitted', 'under_review', 'accepted', 'rejected', 'withdrawn')
        ),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- A student applies once to an opportunity (FR-30).
    CONSTRAINT applications_one_per_student UNIQUE (opportunity_id, student_id)
);
-- "My applications" (student, newest first) and the owner's applicant list (WBS-14.7 indexes).
CREATE INDEX applications_student_time_idx ON applications (student_id, created_at DESC);
CREATE INDEX applications_opportunity_status_idx ON applications (opportunity_id, status);

-- Every status change, written in the same transaction as the change (FR-31, FR-32).
CREATE TABLE application_events (
    id uuid PRIMARY KEY,
    -- The order of the changes, also when two have the same time.
    seq bigint GENERATED ALWAYS AS IDENTITY,
    application_id uuid NOT NULL REFERENCES applications (id) ON DELETE CASCADE,
    -- Who made the change; NULL after that account is deleted.
    actor_id uuid REFERENCES users (id) ON DELETE SET NULL,
    -- NULL for the submission, which has no previous status.
    previous_status text
        CONSTRAINT application_events_previous_valid CHECK (
            previous_status IN ('submitted', 'under_review', 'accepted', 'rejected', 'withdrawn')
        ),
    new_status text NOT NULL
        CONSTRAINT application_events_new_valid CHECK (
            new_status IN ('submitted', 'under_review', 'accepted', 'rejected', 'withdrawn')
        ),
    occurred_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT application_events_changes_status CHECK (
        previous_status IS NULL OR previous_status <> new_status
    )
);
CREATE INDEX application_events_history_idx ON application_events (application_id, seq);
