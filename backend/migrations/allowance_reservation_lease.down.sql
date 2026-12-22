-- Back to the reservation of credit_allowance.up.sql, with no lease.
DROP FUNCTION reserve_ai_allowance(uuid, date, text, text, integer, uuid, timestamptz, interval);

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

ALTER TABLE ai_allowance_reservations DROP COLUMN reserved_at;
