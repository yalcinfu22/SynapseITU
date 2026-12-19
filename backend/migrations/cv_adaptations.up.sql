-- WBS-4.1: CV adaptations and suggestion decisions.
-- Requires the CV profile and credit ledger migrations.

CREATE UNIQUE INDEX cv_adaptor_document_owner_idx
    ON cv_documents (id, user_id);

CREATE UNIQUE INDEX cv_adaptor_run_owner_idx
    ON credit_cv_runs (id, user_id);

CREATE TABLE cv_adaptations (
    id uuid PRIMARY KEY,

    student_id uuid NOT NULL
        REFERENCES student_profiles (user_id)
        ON DELETE CASCADE,

    cv_document_id uuid NOT NULL,

    opportunity_id uuid NOT NULL
        REFERENCES opportunities (id)
        ON DELETE CASCADE,

    credit_run_id uuid NOT NULL UNIQUE,

    consent_version text NOT NULL
        CHECK (consent_version ~ '^[0-9a-f]{64}$'),

    source_digest text NOT NULL
        CHECK (source_digest ~ '^[0-9a-f]{64}$'),

    requirements_digest text NOT NULL
        CHECK (requirements_digest ~ '^[0-9a-f]{64}$'),

    assessments jsonb NOT NULL,

    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT cv_adaptations_document_owner_fk
        FOREIGN KEY (cv_document_id, student_id)
        REFERENCES cv_documents (id, user_id)
        ON DELETE CASCADE,

    CONSTRAINT cv_adaptations_credit_owner_fk
        FOREIGN KEY (credit_run_id, student_id)
        REFERENCES credit_cv_runs (id, user_id)
        ON DELETE CASCADE
        DEFERRABLE INITIALLY DEFERRED,

    CONSTRAINT cv_adaptations_assessments_valid
        CHECK (
            CASE
                WHEN jsonb_typeof(assessments) = 'array'
                THEN jsonb_array_length(assessments) BETWEEN 1 AND 100
                ELSE FALSE
            END
        )
);

CREATE INDEX cv_adaptations_student_idx
    ON cv_adaptations (student_id, created_at DESC);

CREATE INDEX cv_adaptations_document_idx
    ON cv_adaptations (cv_document_id);

CREATE INDEX cv_adaptations_opportunity_idx
    ON cv_adaptations (opportunity_id);

CREATE TABLE cv_suggestions (
    adaptation_id uuid NOT NULL
        REFERENCES cv_adaptations (id)
        ON DELETE CASCADE,

    ordinal integer NOT NULL
        CHECK (ordinal BETWEEN 0 AND 99),

    payload jsonb NOT NULL
        CHECK (jsonb_typeof(payload) = 'object'),

    decision text NOT NULL DEFAULT 'pending'
        CHECK (decision IN ('pending', 'accepted', 'rejected')),

    PRIMARY KEY (adaptation_id, ordinal)
);


-- Keep recovery metadata even if the CV or opportunity is removed
-- while a credit reservation is outstanding.

CREATE TABLE cv_adaptor_claims (
    run_id uuid PRIMARY KEY,

    student_id uuid NOT NULL,

    cv_document_id uuid NOT NULL,

    opportunity_id uuid NOT NULL,

    consent_version text NOT NULL
        CHECK (consent_version ~ '^[0-9a-f]{64}$'),

    requirements_digest text NOT NULL
        CHECK (requirements_digest ~ '^[0-9a-f]{64}$'),

    admitted_at timestamptz NOT NULL DEFAULT clock_timestamp(),

    lease_until timestamptz NOT NULL
        DEFAULT (clock_timestamp() + interval '5 minutes'),

    dispatched_at timestamptz,

    CONSTRAINT cv_adaptor_claim_credit_owner_fk
        FOREIGN KEY (run_id, student_id)
        REFERENCES credit_cv_runs (id, user_id)
        ON DELETE CASCADE
        DEFERRABLE INITIALLY DEFERRED,

    CONSTRAINT cv_adaptor_claim_lease_valid
        CHECK (
            lease_until > admitted_at
            AND (
                dispatched_at IS NULL
                OR (
                    dispatched_at >= admitted_at
                    AND dispatched_at < lease_until
                )
            )
        )
);

CREATE INDEX cv_adaptor_claim_expiry_idx
    ON cv_adaptor_claims (lease_until, run_id);
