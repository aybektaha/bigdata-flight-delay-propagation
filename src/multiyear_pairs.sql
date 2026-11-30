WITH days AS (
    SELECT *, min(CASE WHEN status <> 'consistent_candidate' THEN day END) OVER (
        PARTITION BY tail ORDER BY day DESC RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS bad
    FROM flights WHERE has_tail
), timed AS (
    SELECT *, count(*) OVER (PARTITION BY tail, dep) > 1 AS tied,
        coalesce(max(arr) OVER (PARTITION BY tail ORDER BY dep, yr, id
            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) > dep, false)
        OR coalesce(arr > lead(dep) OVER w, false) AS overlap
    FROM days WHERE status = 'consistent_candidate'
    WINDOW w AS (PARTITION BY tail ORDER BY dep, yr, id)
), pairs AS (
    SELECT *, lead(id) OVER w AS next_id, lead(yr) OVER w AS next_year,
        lead(orig) OVER w AS next_orig, lead(day) OVER w AS next_day,
        lead(dep) OVER w AS next_dep, lead(sd) OVER w AS next_sd,
        lead(tied) OVER w AS next_tied, lead(overlap) OVER w AS next_overlap,
        lead(bad) OVER w AS next_bad, lead(out_delay) OVER w AS next_delay,
        lead(carrier) OVER w AS next_carrier
    FROM timed WINDOW w AS (PARTITION BY tail ORDER BY dep, yr, id)
), checks AS (
    SELECT *, CASE WHEN next_id IS NULL THEN 'no_next_flight'
                   WHEN day = bad OR next_day = next_bad THEN 'blocked_tail_day' END AS first_reason,
        CASE WHEN tied OR next_tied THEN 'tied_departure'
             WHEN overlap OR next_overlap THEN 'overlapping_flights'
             WHEN dest IS NULL OR next_orig IS NULL OR dest <> next_orig THEN 'airport_mismatch'
             WHEN next_dep <= arr THEN 'nonpositive_ground_time' ELSE 'linked' END AS other_reason
    FROM pairs
)
SELECT yr, id, next_year, next_id, dest, carrier, next_carrier, local_hour, in_delay, next_delay,
    next_sd - sa AS scheduled_gap, next_dep - arr AS actual_gap,
    coalesce(first_reason, CASE WHEN day <> next_day THEN 'different_source_date' END,
             other_reason) AS baseline,
    coalesce(first_reason, CASE WHEN least(bad,next_bad) <= greatest(day,next_day)
             THEN 'blocked_date_interval' END, other_reason) AS guarded
FROM checks
