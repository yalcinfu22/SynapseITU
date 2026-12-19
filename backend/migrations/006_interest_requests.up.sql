-- WBS-6.1, part 2: interest requests between a student and an opportunity's owner (FR-33).
-- Applies after 005. Schema: docs/database-design (WBS-14.7), interest_requests.

CREATE TABLE interest_requests (
    id uuid PRIMARY KEY,
    opportunity_id uuid NOT NULL REFERENCES opportunities (id) ON DELETE RESTRICT,
    -- A departing user's private workflow records are deleted (data contract, deletion).
    student_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    owner_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    -- Who sent it; the other side receives it.
    initiator text NOT NULL
        CONSTRAINT interest_requests_initiator_valid CHECK (initiator IN ('student', 'owner')),
    message text CONSTRAINT interest_requests_message_nonblank
        CHECK (message IS NULL OR message ~ '[^[:space:]]'),
    status text NOT NULL DEFAULT 'pending'
        CONSTRAINT interest_requests_status_valid
            CHECK (status IN ('pending', 'accepted', 'declined', 'withdrawn')),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- When the receiver decided or the sender withdrew; NULL while pending.
    decided_at timestamptz,
    CONSTRAINT interest_requests_two_people CHECK (student_id <> owner_id),
    CONSTRAINT interest_requests_decided_time
        CHECK ((status = 'pending') = (decided_at IS NULL))
);
-- One pending request per opportunity, student and owner, whoever sent it (FR-33).
CREATE UNIQUE INDEX interest_requests_one_pending
    ON interest_requests (opportunity_id, student_id, owner_id) WHERE status = 'pending';
-- The requests of a student and of an owner, newest first.
CREATE INDEX interest_requests_student_idx ON interest_requests (student_id, created_at DESC);
CREATE INDEX interest_requests_owner_idx ON interest_requests (owner_id, created_at DESC);
