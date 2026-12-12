CREATE TABLE ai_monthly_usage (
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    month_start date NOT NULL CHECK (EXTRACT(DAY FROM month_start) = 1),
    reserved_count integer NOT NULL DEFAULT 0 CHECK (reserved_count >= 0),
    used_count integer NOT NULL DEFAULT 0 CHECK (used_count >= 0),
    PRIMARY KEY (user_id, month_start)
);

CREATE TABLE ai_allowance_reservations (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL,
    month_start date NOT NULL,
    feature text NOT NULL,
    request_key text NOT NULL,
    state text NOT NULL CHECK (state IN ('reserved', 'settled', 'released')),
    FOREIGN KEY (user_id, month_start)
        REFERENCES ai_monthly_usage (user_id, month_start) ON DELETE CASCADE
);

CREATE INDEX ai_allowance_reservations_usage_idx
    ON ai_allowance_reservations (user_id, month_start);

CREATE UNIQUE INDEX ai_allowance_live_request_idx
    ON ai_allowance_reservations (user_id, feature, request_key)
    WHERE state <> 'released';

CREATE FUNCTION reserve_ai_allowance(
    p_user uuid, p_month date, p_feature text, p_key text, p_limit integer, p_id uuid
) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE
    existing_id uuid;
BEGIN
    -- Serialize duplicate requests even if they arrive in different quota months.
    PERFORM 1 FROM users WHERE id = p_user FOR NO KEY UPDATE;
    SELECT id INTO existing_id
    FROM ai_allowance_reservations
    WHERE user_id = p_user AND feature = p_feature AND request_key = p_key
      AND state <> 'released';
    IF FOUND THEN
        RETURN existing_id;
    END IF;

    INSERT INTO ai_monthly_usage (user_id, month_start)
    VALUES (p_user, p_month)
    ON CONFLICT (user_id, month_start) DO NOTHING;

    -- The atomic update locks the monthly row and rechecks capacity after waiting.
    UPDATE ai_monthly_usage
    SET reserved_count = reserved_count + 1
    WHERE user_id = p_user AND month_start = p_month
      AND reserved_count::bigint + used_count < p_limit;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    INSERT INTO ai_allowance_reservations (id, user_id, month_start, feature, request_key, state)
    VALUES (p_id, p_user, p_month, p_feature, p_key, 'reserved');
    RETURN p_id;
END;
$$;

CREATE FUNCTION finish_ai_allowance(p_id uuid, p_settle boolean)
RETURNS boolean LANGUAGE plpgsql AS $$
DECLARE
    reservation ai_allowance_reservations%ROWTYPE;
BEGIN
    UPDATE ai_allowance_reservations
    SET state = CASE WHEN p_settle THEN 'settled' ELSE 'released' END
    WHERE id = p_id AND state = 'reserved'
    RETURNING * INTO reservation;
    IF FOUND THEN
        UPDATE ai_monthly_usage
        SET reserved_count = reserved_count - 1,
            used_count = used_count + CASE WHEN p_settle THEN 1 ELSE 0 END
        WHERE user_id = reservation.user_id AND month_start = reservation.month_start;
        RETURN true;
    END IF;
    RETURN EXISTS (SELECT 1 FROM ai_allowance_reservations WHERE id = p_id);
END;
$$;
