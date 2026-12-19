CREATE TABLE app_settings (
    key text PRIMARY KEY,
    value jsonb NOT NULL,
    updated_at timestamptz NOT NULL,
    CHECK (CASE
        WHEN key IN ('ai_feature.ai_search', 'ai_feature.cv_adaptor', 'ai_feature.cv_summary',
                     'ai_feature.discovery', 'ai_feature.candidate_ranking', 'ai_feature.chatbot',
                     'ai_feature.knowledge_search')
            THEN jsonb_typeof(value) = 'boolean'
        WHEN key IN ('monthly_limit', 'answer_upvote_reward', 'accepted_answer_reward',
                     'profile_completion_reward', 'verified_user_post_reward',
                     'minimum_question_boost', 'extra_cv_adaptor_run_cost')
            THEN jsonb_typeof(value) = 'number' AND value::text ~ '^(0|[1-9][0-9]*)$'
                 AND value <= '2147483647'::jsonb
                 AND (key <> 'minimum_question_boost' OR value <> '0'::jsonb)
        ELSE false END)
);

CREATE TABLE admin_audit_events (
    id uuid PRIMARY KEY,
    admin_id uuid REFERENCES users(id) ON DELETE RESTRICT,
    action text NOT NULL,
    target_type text NOT NULL,
    target_ref text NOT NULL,
    details jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (details = '{}'::jsonb),
    occurred_at timestamptz NOT NULL
);
CREATE INDEX admin_audit_time_idx ON admin_audit_events (occurred_at DESC, id DESC);

CREATE FUNCTION reject_admin_audit_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Administrative audit records are append-only';
END;
$$;
CREATE TRIGGER immutable_admin_audit BEFORE UPDATE OR DELETE OR TRUNCATE ON admin_audit_events
    FOR EACH STATEMENT EXECUTE FUNCTION reject_admin_audit_mutation();
