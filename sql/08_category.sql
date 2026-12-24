-- Stage 8 · 类目维度
-- 输入：清洗后的 ub（100,095,182 行；全五列去重；北京时间 9 日窗；合法四类行为）。
-- 只有 category_id，没有类目名称、商品价格、毛利或商品维表，不编造类目语义。
-- “类目 buy/pv”是事件次数比：该 category_id 的 buy 行数 ÷ pv 行数 ×100%，不是用户转化概率，也没有先后顺序。
-- 小样本过滤：主要事件比值榜单要求该 category_id 期内 pv_events >= 1000；另给阈值敏感性与未过滤的噪声示例。

-- @query _build_category_metrics
CREATE OR REPLACE TEMP TABLE category_metrics AS
SELECT
    category_id,
    count(*) FILTER (WHERE behavior_type = 'pv') AS pv_events,
    count(*) FILTER (WHERE behavior_type = 'fav') AS fav_events,
    count(*) FILTER (WHERE behavior_type = 'cart') AS cart_events,
    count(*) FILTER (WHERE behavior_type = 'buy') AS buy_events,
    count(DISTINCT user_id) FILTER (WHERE behavior_type = 'pv') AS pv_users,
    count(DISTINCT user_id) FILTER (WHERE behavior_type = 'buy') AS buyer_users
FROM ub
GROUP BY category_id;

-- @query category_overview
WITH summarized AS (
    SELECT
        count(*) AS categories_in_clean,
        count(*) FILTER (WHERE pv_events > 0) AS categories_with_pv,
        count(*) FILTER (WHERE buy_events > 0) AS categories_with_buy,
        count(*) FILTER (WHERE pv_events = 0 AND buy_events > 0) AS buy_categories_without_pv,
        count(*) FILTER (WHERE pv_events >= 1000) AS categories_pv_ge_1000,
        sum(pv_events) AS total_pv_events,
        sum(buy_events) AS total_buy_events,
        sum(pv_events) FILTER (WHERE pv_events >= 1000) AS pv_events_in_pv_ge_1000,
        sum(buy_events) FILTER (WHERE pv_events >= 1000) AS buy_events_in_pv_ge_1000,
        sum(pv_events) FILTER (WHERE pv_events = 0) AS pv_events_in_no_pv_categories,
        sum(buy_events) FILTER (WHERE pv_events = 0) AS buy_events_in_no_pv_categories
    FROM category_metrics
)
SELECT
    (SELECT count(DISTINCT category_id) FROM ub_raw) AS raw_categories,
    categories_in_clean,
    (SELECT categories_in_clean - (SELECT count(DISTINCT category_id) FROM ub_raw)) AS clean_minus_raw_categories,
    categories_with_pv,
    categories_with_buy,
    buy_categories_without_pv,
    categories_pv_ge_1000,
    round(100.0 * categories_pv_ge_1000 / categories_in_clean, 4) AS pct_categories_pv_ge_1000,
    total_pv_events,
    total_buy_events,
    pv_events_in_pv_ge_1000,
    buy_events_in_pv_ge_1000,
    round(100.0 * pv_events_in_pv_ge_1000 / total_pv_events, 4) AS pct_pv_events_covered_by_pv_ge_1000,
    round(100.0 * buy_events_in_pv_ge_1000 / total_buy_events, 4) AS pct_buy_events_covered_by_pv_ge_1000,
    pv_events_in_no_pv_categories,
    buy_events_in_no_pv_categories,
    round(100.0 * buy_events_in_no_pv_categories / total_buy_events, 6) AS pct_buy_events_in_no_pv_categories
FROM summarized;

-- @query top10_by_buy_events
WITH ranked AS (
    SELECT
        category_id, pv_events, pv_users, buy_events, buyer_users,
        round(100.0 * buy_events / NULLIF(pv_events, 0), 4) AS buy_to_pv_event_pct,
        round(buy_events * 1.0 / NULLIF(buyer_users, 0), 2) AS buy_events_per_buyer,
        row_number() OVER (ORDER BY buy_events DESC, category_id) AS purchase_rank
    FROM category_metrics
    WHERE buy_events > 0
)
SELECT
    purchase_rank,
    category_id,
    pv_events,
    pv_users,
    buy_events,
    buyer_users,
    buy_to_pv_event_pct,
    buy_events_per_buyer,
    round(100.0 * buy_events / sum(buy_events) OVER (), 4) AS buy_event_share_pct,
    round(100.0 * sum(buy_events) OVER (ORDER BY purchase_rank) / sum(buy_events) OVER (), 4) AS cumulative_buy_event_share_pct
FROM ranked
ORDER BY purchase_rank
LIMIT 10;

-- @query top10_by_event_ratio_pv_ge_1000
WITH eligible AS (
    SELECT
        category_id, pv_events, pv_users, buy_events, buyer_users,
        100.0 * buy_events / pv_events AS event_ratio_pct,
        round(100.0 * buy_events / pv_events, 4) AS buy_to_pv_event_pct,
        round(pv_events * 1.0 / NULLIF(pv_users, 0), 2) AS pv_events_per_pv_user,
        round(buy_events * 1.0 / NULLIF(buyer_users, 0), 2) AS buy_events_per_buyer,
        CASE WHEN buyer_users > pv_users THEN TRUE ELSE FALSE END AS buyer_users_exceed_pv_users
    FROM category_metrics
    WHERE pv_events >= 1000
)
SELECT
    row_number() OVER (ORDER BY event_ratio_pct DESC, buy_events DESC, category_id) AS ratio_rank,
    category_id,
    pv_events,
    pv_users,
    buy_events,
    buyer_users,
    buy_to_pv_event_pct,
    pv_events_per_pv_user,
    buy_events_per_buyer,
    buyer_users_exceed_pv_users
FROM eligible
ORDER BY ratio_rank
LIMIT 10;

-- @query naive_top_event_ratio_unfiltered
SELECT
    category_id,
    pv_events,
    pv_users,
    buy_events,
    buyer_users,
    round(100.0 * buy_events / pv_events, 2) AS buy_to_pv_event_pct
FROM category_metrics
WHERE pv_events > 0
ORDER BY buy_events * 1.0 / pv_events DESC, buy_events DESC, category_id
LIMIT 5;

-- @query ratio_threshold_sensitivity
SELECT
    thresholds.min_pv_events,
    count(*) FILTER (WHERE c.pv_events >= thresholds.min_pv_events) AS eligible_categories,
    count(*) FILTER (WHERE c.pv_events >= thresholds.min_pv_events AND c.buy_events > 0) AS eligible_categories_with_buy,
    sum(c.buy_events) FILTER (WHERE c.pv_events >= thresholds.min_pv_events) AS eligible_buy_events,
    round(100.0 * sum(c.buy_events) FILTER (WHERE c.pv_events >= thresholds.min_pv_events) / sum(c.buy_events), 4) AS buy_event_coverage_pct,
    round(max(c.buy_events * 100.0 / NULLIF(c.pv_events, 0)) FILTER (WHERE c.pv_events >= thresholds.min_pv_events), 4) AS max_event_ratio_pct
FROM category_metrics AS c
CROSS JOIN (VALUES (1), (100), (1000), (10000)) AS thresholds(min_pv_events)
GROUP BY thresholds.min_pv_events
ORDER BY thresholds.min_pv_events;

-- @query ratio_distribution_pv_ge_1000
WITH ratios AS (
    SELECT
        category_id,
        buy_events,
        100.0 * buy_events / pv_events AS event_ratio_pct
    FROM category_metrics
    WHERE pv_events >= 1000
)
SELECT
    count(*) AS eligible_categories,
    count(*) FILTER (WHERE buy_events > 0) AS eligible_with_buy,
    round(min(event_ratio_pct), 4) AS min_ratio_pct,
    round(quantile_cont(event_ratio_pct, 0.25), 4) AS p25_pct,
    round(median(event_ratio_pct), 4) AS median_pct,
    round(quantile_cont(event_ratio_pct, 0.75), 4) AS p75_pct,
    round(quantile_cont(event_ratio_pct, 0.90), 4) AS p90_pct,
    round(quantile_cont(event_ratio_pct, 0.95), 4) AS p95_pct,
    round(max(event_ratio_pct), 4) AS max_pct
FROM ratios;

-- @query buy_event_concentration
WITH ranked AS (
    SELECT
        category_id,
        buy_events,
        row_number() OVER (ORDER BY buy_events DESC, category_id) AS purchase_rank
    FROM category_metrics
), totals AS (
    SELECT sum(buy_events) AS total_buy_events FROM category_metrics
)
SELECT
    cutoffs.top_n,
    count(r.category_id) FILTER (WHERE r.buy_events > 0) AS categories_with_buy_in_top_n,
    sum(r.buy_events) AS buy_events_in_top_n,
    round(100.0 * sum(r.buy_events) / max(t.total_buy_events), 4) AS buy_event_share_pct
FROM (VALUES (10), (100), (1000)) AS cutoffs(top_n)
JOIN ranked AS r ON r.purchase_rank <= cutoffs.top_n
CROSS JOIN totals AS t
GROUP BY cutoffs.top_n
ORDER BY cutoffs.top_n;

-- @query category_metric_reconciliation
SELECT
    count(*) AS categories,
    sum(pv_events) AS pv_events,
    sum(fav_events) AS fav_events,
    sum(cart_events) AS cart_events,
    sum(buy_events) AS buy_events,
    count(*) FILTER (WHERE category_id IS NULL) AS null_category_rows,
    (SELECT count(*) FILTER (WHERE behavior_type = 'pv') FROM ub) AS pv_in_ub,
    (SELECT count(*) FILTER (WHERE behavior_type = 'fav') FROM ub) AS fav_in_ub,
    (SELECT count(*) FILTER (WHERE behavior_type = 'cart') FROM ub) AS cart_in_ub,
    (SELECT count(*) FILTER (WHERE behavior_type = 'buy') FROM ub) AS buy_in_ub
FROM category_metrics;
