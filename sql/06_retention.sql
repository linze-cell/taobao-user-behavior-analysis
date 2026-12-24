-- Stage 6 · 复购与留存
-- 输入：清洗后的 ub（已去重；北京时间 dt；2017-11-25～2017-12-03 共 9 个自然日）。
--
-- 复购两种口径：
--   A. 购买次数 >= 2 的购买用户 / 全部购买用户（原文口径）
--   B. 购买天数 >= 2 的购买用户 / 全部购买用户（按北京时间自然日去重）
-- 相邻购买间隔：
--   A. 事件相邻：同一用户 buy 事件按 dt 排序，相邻两笔的时间间隔（秒 / 86400，按完整 24h 向下取整）
--   B. 购买日相邻：同一用户去重后的购买日期排序，相邻两个购买日相差的自然日数
-- 留存：
--   active = 当日有任意合法行为（pv/fav/cart/buy 任一种）；同一用户同一天只算 1 次。
--   cohort = 用户在观察窗内首次出现行为的日期（不是真实首次注册/首访）。
--   第 n 日留存 = cohort 用户在 first_active + n 个自然日当天仍活跃的人数 / cohort 人数；
--   这是“精确第 n 日当天回访”，不是 n 日内累计留存；只计算 first_active + n <= 最大观察日的可观测格子。

-- @query _build_buyer_summary
CREATE OR REPLACE TEMP TABLE buyer_summary AS
SELECT
    user_id,
    count(*) AS buy_events,
    count(DISTINCT CAST(dt AS DATE)) AS buy_days,
    min(dt) AS first_buy_dt,
    max(dt) AS last_buy_dt
FROM ub
WHERE behavior_type = 'buy'
GROUP BY user_id;

-- @query _build_event_buy_gaps
CREATE OR REPLACE TEMP TABLE event_buy_gaps AS
WITH ordered AS (
    SELECT
        user_id,
        dt AS buy_dt,
        lag(dt) OVER (PARTITION BY user_id ORDER BY dt, item_id, category_id) AS previous_buy_dt
    FROM ub
    WHERE behavior_type = 'buy'
)
SELECT
    user_id,
    buy_dt,
    previous_buy_dt,
    date_diff('second', previous_buy_dt, buy_dt) AS gap_seconds,
    date_diff('second', previous_buy_dt, buy_dt) / 86400.0 AS gap_exact_days,
    CAST(FLOOR(date_diff('second', previous_buy_dt, buy_dt) / 86400.0) AS INTEGER) AS gap_full_days
FROM ordered
WHERE previous_buy_dt IS NOT NULL;

-- @query _build_buy_day_gaps
CREATE OR REPLACE TEMP TABLE buy_day_gaps AS
WITH purchase_days AS (
    SELECT DISTINCT user_id, CAST(dt AS DATE) AS buy_day
    FROM ub
    WHERE behavior_type = 'buy'
), with_previous AS (
    SELECT
        user_id,
        buy_day,
        lag(buy_day) OVER (PARTITION BY user_id ORDER BY buy_day) AS previous_buy_day
    FROM purchase_days
)
SELECT
    user_id,
    buy_day,
    previous_buy_day,
    date_diff('day', previous_buy_day, buy_day) AS gap_days
FROM with_previous
WHERE previous_buy_day IS NOT NULL;

-- @query _build_user_day_activity
CREATE OR REPLACE TEMP TABLE user_day_activity AS
SELECT DISTINCT user_id, CAST(dt AS DATE) AS activity_day
FROM ub;

-- @query _build_cohort_base
CREATE OR REPLACE TEMP TABLE cohort_base AS
SELECT user_id, min(activity_day) AS cohort_day
FROM user_day_activity
GROUP BY user_id;

-- @query _build_cohort_sizes
CREATE OR REPLACE TEMP TABLE cohort_sizes AS
SELECT
    cohort_day,
    dayname(cohort_day) AS weekday_name,
    count(*) AS cohort_size
FROM cohort_base
GROUP BY 1, 2;

-- @query _build_retention_panel
CREATE OR REPLACE TEMP TABLE retention_panel AS
WITH offsets AS (
    SELECT CAST(UNNEST(GENERATE_SERIES(0, 8)) AS INTEGER) AS day_offset
), bounds AS (
    SELECT max(activity_day) AS max_observed_day FROM user_day_activity
)
SELECT
    c.cohort_day,
    c.weekday_name,
    c.cohort_size,
    o.day_offset,
    count(a.user_id) AS retained_users,
    round(100.0 * count(a.user_id) / c.cohort_size, 4) AS retention_pct
FROM cohort_sizes AS c
CROSS JOIN offsets AS o
CROSS JOIN bounds AS b
LEFT JOIN cohort_base AS f ON f.cohort_day = c.cohort_day
LEFT JOIN user_day_activity AS a
  ON a.user_id = f.user_id
 AND a.activity_day = c.cohort_day + o.day_offset
WHERE c.cohort_day + o.day_offset <= b.max_observed_day
GROUP BY 1, 2, 3, 4;

-- @query repeat_purchase_rates
WITH counts AS (
    SELECT
        count(*) AS buyer_users,
        count(*) FILTER (WHERE buy_events >= 2) AS event_repeaters,
        count(*) FILTER (WHERE buy_days >= 2) AS day_repeaters,
        count(*) FILTER (WHERE buy_events >= 2 AND buy_days = 1) AS event_repeat_single_day_users,
        count(*) FILTER (WHERE buy_events = 1) AS single_purchase_event_users
    FROM buyer_summary
)
SELECT
    buyer_users,
    event_repeaters,
    round(100.0 * event_repeaters / buyer_users, 4) AS event_repeat_rate_pct,
    day_repeaters,
    round(100.0 * day_repeaters / buyer_users, 4) AS day_repeat_rate_pct,
    round(100.0 * (event_repeaters - day_repeaters) / buyer_users, 4) AS rate_gap_percentage_points,
    event_repeat_single_day_users,
    round(100.0 * event_repeat_single_day_users / NULLIF(event_repeaters, 0), 4) AS single_day_share_of_event_repeaters_pct,
    single_purchase_event_users
FROM counts;

-- @query event_gap_distribution
WITH grouped AS (
    SELECT gap_full_days AS gap_days, count(*) AS adjacent_pairs
    FROM event_buy_gaps
    GROUP BY 1
)
SELECT
    gap_days,
    adjacent_pairs,
    round(100.0 * adjacent_pairs / sum(adjacent_pairs) OVER (), 4) AS pct_of_pairs
FROM grouped
ORDER BY gap_days;

-- @query event_gap_summary
SELECT
    count(*) AS adjacent_pairs,
    count(DISTINCT user_id) AS buyers_with_adjacent_pairs,
    round(avg(gap_exact_days), 4) AS mean_gap_days,
    round(median(gap_exact_days), 4) AS median_gap_days,
    round(min(gap_exact_days), 4) AS min_gap_days,
    round(max(gap_exact_days), 4) AS max_gap_days,
    count(*) FILTER (WHERE gap_seconds = 0) AS zero_second_pairs,
    count(*) FILTER (WHERE gap_seconds < 86400) AS under_24h_pairs,
    round(100.0 * count(*) FILTER (WHERE gap_seconds < 86400) / count(*), 4) AS under_24h_share_pct
FROM event_buy_gaps;

-- @query purchase_day_gap_distribution
WITH grouped AS (
    SELECT gap_days, count(*) AS adjacent_day_pairs
    FROM buy_day_gaps
    GROUP BY 1
)
SELECT
    gap_days,
    adjacent_day_pairs,
    round(100.0 * adjacent_day_pairs / sum(adjacent_day_pairs) OVER (), 4) AS pct_of_pairs
FROM grouped
ORDER BY gap_days;

-- @query purchase_day_gap_summary
SELECT
    count(*) AS adjacent_day_pairs,
    count(DISTINCT user_id) AS buyers_with_adjacent_day_pairs,
    round(avg(gap_days), 4) AS mean_gap_days,
    round(median(gap_days), 4) AS median_gap_days,
    min(gap_days) AS min_gap_days,
    max(gap_days) AS max_gap_days
FROM buy_day_gaps;

-- @query cohort_sizes
SELECT cohort_day, weekday_name, cohort_size
FROM cohort_sizes
ORDER BY cohort_day;

-- @query retention_panel
SELECT cohort_day, weekday_name, cohort_size, day_offset, retained_users, retention_pct
FROM retention_panel
ORDER BY cohort_day, day_offset;

-- @query retention_by_offset
SELECT
    day_offset,
    count(*) AS observable_cohorts,
    sum(cohort_size) AS eligible_users,
    sum(retained_users) AS retained_users,
    round(100.0 * sum(retained_users) / sum(cohort_size), 4) AS weighted_retention_pct,
    round(CAST(sum(CAST(retention_pct AS DECIMAL(18, 4))) AS DECIMAL(18, 4)) / count(*), 4) AS unweighted_mean_cohort_pct,
    min(retention_pct) AS min_cohort_pct,
    max(retention_pct) AS max_cohort_pct
FROM retention_panel
GROUP BY day_offset
ORDER BY day_offset;

-- @query cohort_retention_detail
SELECT
    c.cohort_day,
    c.weekday_name,
    c.cohort_size,
    max(p.retained_users) FILTER (WHERE p.day_offset = 1) AS d1_retained_users,
    max(p.retention_pct) FILTER (WHERE p.day_offset = 1) AS d1_retention_pct,
    max(p.retained_users) FILTER (WHERE p.day_offset = 3) AS d3_retained_users,
    max(p.retention_pct) FILTER (WHERE p.day_offset = 3) AS d3_retention_pct,
    max(p.retained_users) FILTER (WHERE p.day_offset = 7) AS d7_retained_users,
    max(p.retention_pct) FILTER (WHERE p.day_offset = 7) AS d7_retention_pct
FROM cohort_sizes AS c
LEFT JOIN retention_panel AS p USING (cohort_day, weekday_name, cohort_size)
GROUP BY 1, 2, 3
ORDER BY c.cohort_day;

-- @query retention_totals_check
SELECT
    (SELECT count(*) FROM user_day_activity) AS user_day_rows,
    (SELECT count(*) FROM cohort_base) AS users_in_cohorts,
    (SELECT sum(cohort_size) FROM cohort_sizes) AS cohort_size_sum,
    (SELECT count(*) FROM retention_panel) AS panel_cells,
    (SELECT count(*) FROM retention_panel WHERE day_offset = 0) AS day0_cohorts,
    (SELECT count(*) FROM retention_panel WHERE day_offset = 0 AND retained_users = cohort_size) AS day0_cells_equal_cohort_size;
