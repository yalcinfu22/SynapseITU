-- A reservation that is not finished after its lease belongs to a run that stopped
-- (the process was killed, so no settle and no release came). The next reservation of
-- the same student releases it; the runs that are left do not count it.
ALTER TABLE ai_allowance_reservations
    ADD COLUMN reserved_at timestamptz NOT NULL DEFAULT clock_timestamp();

DROP FUNCTION reserve_ai_allowance(uuid, date, text, text, integer, uuid);

CREATE FUNCTION reserve_ai_allowance(
    p_user uuid, p_month date, p_feature text, p_key text, p_limit integer, p_id uuid,
    p_now timestamptz DEFAULT clock_timestamp(),
    p_lease interval DEFAULT interval '15 minutes'
) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE
    existing_id uuid;
BEGIN
    -- Serialize duplicate requests even if they arrive in different quota months.
    PERFORM 1 FROM users WHERE id = p_user FOR NO KEY UPDATE;

    -- Release the stale reservations of this student, each in the count of its own month.
    -- The lock of the user row above makes two requests release a row only once.
    WITH stale AS (
        UPDATE ai_allowance_reservations
        SET state = 'released'
        WHERE user_id = p_user AND state = 'reserved' AND reserved_at <= p_now - p_lease
        RETURNING month_start
    )
    UPDATE ai_monthly_usage AS monthly
    SET reserved_count = monthly.reserved_count - released.n
    FROM (SELECT month_start, count(*)::integer AS n FROM stale GROUP BY month_start) AS released
    WHERE monthly.user_id = p_user AND monthly.month_start = released.month_start;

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

    INSERT INTO ai_allowance_reservations
        (id, user_id, month_start, feature, request_key, state, reserved_at)
    VALUES (p_id, p_user, p_month, p_feature, p_key, 'reserved', p_now);
    RETURN p_id;
END;
$$;
