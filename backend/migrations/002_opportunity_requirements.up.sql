-- WBS-5.1: structured requirements of an opportunity and its first publication time.
-- Applies after 001_baseline (WBS-14.3). Schema: docs/database-design (WBS-14.7).

-- The first time the opportunity was published. NULL means it was never public, so only
-- its owner sees it, also after it is archived straight from draft.
ALTER TABLE opportunities ADD COLUMN published_at timestamptz;
-- Existing open and closed opportunities were public: use their creation time.
UPDATE opportunities SET published_at = created_at WHERE status IN ('open', 'closed');
ALTER TABLE opportunities ADD CONSTRAINT opportunities_public_status_published
    CHECK (status NOT IN ('open', 'closed') OR published_at IS NOT NULL);

CREATE TABLE opportunity_requirements (
    id uuid PRIMARY KEY,
    opportunity_id uuid NOT NULL REFERENCES opportunities (id) ON DELETE CASCADE,
    -- The order in which the owner entered the requirements.
    position integer NOT NULL
        CONSTRAINT opportunity_requirements_position_nonnegative CHECK (position >= 0),
    -- The rule vocabulary of the data contract; the service checks each threshold shape.
    rule_type text NOT NULL
        CONSTRAINT opportunity_requirements_rule_type_valid CHECK (
            rule_type IN ('degree_level', 'field_of_study', 'skill', 'language', 'grade')
        ),
    threshold jsonb NOT NULL
        CONSTRAINT opportunity_requirements_threshold_object
            CHECK (jsonb_typeof(threshold) = 'object'),
    must_have boolean NOT NULL DEFAULT true,
    -- NaN is greater than every number in PostgreSQL, so the upper bound also rejects it.
    weight numeric NOT NULL DEFAULT 1
        CONSTRAINT opportunity_requirements_weight_range CHECK (weight >= 0 AND weight <= 100),
    CONSTRAINT opportunity_requirements_position_unique UNIQUE (opportunity_id, position)
);

-- Open opportunities are read often by eligibility, AI search and the chatbot (list_open).
CREATE INDEX opportunities_open_idx ON opportunities (created_at DESC) WHERE status = 'open';
