-- Stage 3 · 流量与整体 KPI
-- 全部分析基于已清洗的 ub（去重 + 北京时间 9 日窗 + 四类合法行为）。
-- 明确区分 UV 的两种口径：有 pv 的去重用户数 vs 任一路径行为活跃的去重用户数。

-- @query total_kpis
WITH base AS (
    SELECT
        count(*) AS total_events,
        count(*) FILTER (WHERE behavior_type = 'pv') AS pv_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'pv') AS uv_pv,
        count(DISTINCT user_id) AS uv_all_active,
        count(*) FILTER (WHERE behavior_type = 'buy') AS buy_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'buy') AS buyer_users
    FROM ub
)
SELECT
    total_events,
    pv_events,
    uv_pv,
    uv_all_active,
    uv_all_active - uv_pv AS all_active_but_no_pv_users,
    buy_events,
    buyer_users,
    round(pv_events * 1.0 / NULLIF(uv_pv, 0), 2) AS pv_per_uv_pv,
    round(pv_events * 1.0 / NULLIF(uv_all_active, 0), 2) AS pv_per_uv_all_active,
    round(buy_events * 1.0 / NULLIF(buyer_users, 0), 2) AS buy_events_per_buyer
FROM base;

-- @query behavior_structure
WITH counts AS (
    SELECT behavior_type, count(*) AS event_count
    FROM ub
    GROUP BY behavior_type
), with_share AS (
    SELECT
        behavior_type,
        event_count,
        round(100.0 * event_count / sum(event_count) OVER (), 4) AS pct_of_events
    FROM counts
)
SELECT behavior_type, event_count, pct_of_events
FROM with_share
ORDER BY CASE behavior_type WHEN 'pv' THEN 1 WHEN 'fav' THEN 2 WHEN 'cart' THEN 3 WHEN 'buy' THEN 4 ELSE 5 END;

-- @query daily_kpis
WITH daily AS (
    SELECT
        CAST(dt AS DATE) AS activity_date,
        dayname(CAST(dt AS DATE)) AS weekday_name,
        count(*) FILTER (WHERE behavior_type = 'pv') AS pv_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'pv') AS uv_pv,
        count(DISTINCT user_id) AS uv_all_active,
        count(*) FILTER (WHERE behavior_type = 'buy') AS buy_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'buy') AS buyer_users
    FROM ub
    GROUP BY 1, 2
)
SELECT
    activity_date,
    weekday_name,
    pv_events,
    uv_pv,
    round(pv_events * 1.0 / NULLIF(uv_pv, 0), 2) AS pv_per_uv_pv,
    uv_all_active,
    round(pv_events * 1.0 / NULLIF(uv_all_active, 0), 2) AS pv_per_uv_all_active,
    buy_events,
    buyer_users,
    round(buy_events * 1.0 / NULLIF(buyer_users, 0), 2) AS buy_events_per_buyer
FROM daily
ORDER BY activity_date;

-- @query daily_total_reconciliation
WITH daily AS (
    SELECT
        CAST(dt AS DATE) AS activity_date,
        count(*) FILTER (WHERE behavior_type = 'pv') AS pv_events,
        count(*) FILTER (WHERE behavior_type = 'fav') AS fav_events,
        count(*) FILTER (WHERE behavior_type = 'cart') AS cart_events,
        count(*) FILTER (WHERE behavior_type = 'buy') AS buy_events
    FROM ub
    GROUP BY 1
)
SELECT
    count(*) AS date_count,
    sum(pv_events) AS pv_from_daily,
    sum(fav_events) AS fav_from_daily,
    sum(cart_events) AS cart_from_daily,
    sum(buy_events) AS buy_from_daily,
    (SELECT count(*) FILTER (WHERE behavior_type = 'pv') FROM ub) AS pv_overall,
    (SELECT count(*) FILTER (WHERE behavior_type = 'fav') FROM ub) AS fav_overall,
    (SELECT count(*) FILTER (WHERE behavior_type = 'cart') FROM ub) AS cart_overall,
    (SELECT count(*) FILTER (WHERE behavior_type = 'buy') FROM ub) AS buy_overall
FROM daily;

-- @query first_last_day_change
WITH daily AS (
    SELECT
        CAST(dt AS DATE) AS activity_date,
        count(*) FILTER (WHERE behavior_type = 'pv') AS pv_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'pv') AS uv_pv,
        count(*) FILTER (WHERE behavior_type = 'buy') AS buy_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'buy') AS buyer_users
    FROM ub
    GROUP BY 1
), ranked AS (
    SELECT
        first_value(activity_date) OVER (ORDER BY activity_date) AS first_date,
        first_value(pv_events) OVER (ORDER BY activity_date ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS first_pv,
        first_value(buy_events) OVER (ORDER BY activity_date ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS first_buy,
        first_value(uv_pv) OVER (ORDER BY activity_date ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS first_uv_pv,
        first_value(buyer_users) OVER (ORDER BY activity_date ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS first_buyers,
        last_value(activity_date) OVER (ORDER BY activity_date ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS last_date,
        last_value(pv_events) OVER (ORDER BY activity_date ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS last_pv,
        last_value(buy_events) OVER (ORDER BY activity_date ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS last_buy,
        last_value(buyer_users) OVER (ORDER BY activity_date ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS last_buyers
    FROM daily
)
SELECT
    first_date, last_date, first_pv, last_pv,
    round(100.0 * (last_pv - first_pv) / first_pv, 2) AS pv_change_pct,
    first_buy, last_buy,
    round(100.0 * (last_buy - first_buy) / first_buy, 2) AS buy_change_pct,
    first_buyers, last_buyers,
    round(100.0 * (last_buyers - first_buyers) / first_buyers, 2) AS buyer_users_change_pct
FROM ranked
LIMIT 1;

-- @query daily_growth
WITH daily AS (
    SELECT
        CAST(dt AS DATE) AS activity_date,
        count(*) FILTER (WHERE behavior_type = 'pv') AS pv_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'pv') AS uv_pv,
        count(*) FILTER (WHERE behavior_type = 'buy') AS buy_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'buy') AS buyer_users
    FROM ub
    GROUP BY 1
), with_previous AS (
    SELECT
        *,
        lag(pv_events) OVER (ORDER BY activity_date) AS previous_pv,
        lag(buy_events) OVER (ORDER BY activity_date) AS previous_buy
    FROM daily
)
SELECT
    activity_date,
    pv_events,
    previous_pv,
    round(100.0 * (pv_events - previous_pv) / NULLIF(previous_pv, 0), 2) AS pv_dod_pct,
    buy_events,
    previous_buy,
    round(100.0 * (buy_events - previous_buy) / NULLIF(previous_buy, 0), 2) AS buy_dod_pct,
    uv_pv,
    buyer_users
FROM with_previous
ORDER BY activity_date;

-- @query weekend_pair_compare
WITH daily AS (
    SELECT
        CAST(dt AS DATE) AS activity_date,
        count(*) FILTER (WHERE behavior_type = 'pv') AS pv_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'pv') AS uv_pv,
        count(*) FILTER (WHERE behavior_type = 'buy') AS buy_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'buy') AS buyer_users
    FROM ub
    GROUP BY 1
), first_weekend AS (
    SELECT
        sum(pv_events) AS pv_sum,
        avg(uv_pv) AS avg_daily_uv_pv,
        avg(pv_events * 1.0 / uv_pv) AS avg_daily_pv_per_uv,
        sum(buy_events) AS buy_sum,
        avg(buyer_users) AS avg_daily_buyers
    FROM daily
    WHERE activity_date IN (DATE '2017-11-25', DATE '2017-11-26')
), last_weekend AS (
    SELECT
        sum(pv_events) AS pv_sum,
        avg(uv_pv) AS avg_daily_uv_pv,
        avg(pv_events * 1.0 / uv_pv) AS avg_daily_pv_per_uv,
        sum(buy_events) AS buy_sum,
        avg(buyer_users) AS avg_daily_buyers
    FROM daily
    WHERE activity_date IN (DATE '2017-12-02', DATE '2017-12-03')
)
SELECT
    f.pv_sum AS first_weekend_pv,
    l.pv_sum AS last_weekend_pv,
    round(100.0 * (l.pv_sum - f.pv_sum) / f.pv_sum, 2) AS pv_change_pct,
    round(f.avg_daily_uv_pv, 2) AS first_weekend_avg_daily_uv_pv,
    round(l.avg_daily_uv_pv, 2) AS last_weekend_avg_daily_uv_pv,
    round(100.0 * (l.avg_daily_uv_pv - f.avg_daily_uv_pv) / f.avg_daily_uv_pv, 2) AS uv_change_pct,
    round(f.avg_daily_pv_per_uv, 2) AS first_weekend_avg_daily_pv_per_uv,
    round(l.avg_daily_pv_per_uv, 2) AS last_weekend_avg_daily_pv_per_uv,
    round(100.0 * (l.avg_daily_pv_per_uv - f.avg_daily_pv_per_uv) / f.avg_daily_pv_per_uv, 2) AS pv_per_uv_change_pct,
    f.buy_sum AS first_weekend_buy,
    l.buy_sum AS last_weekend_buy,
    round(100.0 * (l.buy_sum - f.buy_sum) / f.buy_sum, 2) AS buy_change_pct,
    round(f.avg_daily_buyers, 2) AS first_weekend_avg_daily_buyers,
    round(l.avg_daily_buyers, 2) AS last_weekend_avg_daily_buyers,
    round(100.0 * (l.avg_daily_buyers - f.avg_daily_buyers) / f.avg_daily_buyers, 2) AS buyers_change_pct
FROM first_weekend AS f CROSS JOIN last_weekend AS l;
