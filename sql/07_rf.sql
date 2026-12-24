-- Stage 7 · RF 用户分层（只有 Recency 与 Frequency；数据集没有金额字段，不构造 M）
-- 输入：清洗后的 ub（全五列去重；北京时间 dt；9 日窗口）。
-- 范围：只有期内至少一次 buy 的购买用户进入 RF；从未购买者没有 F>0 或最近购买日，不强行打低分。
--
-- R = DATE '2017-12-04' − 最近一次购买的自然日日期（天；快照日固定；购买日在 11-25～12-03 则 R=1～9）
-- F = 期内 buy 事件记录数（去重后的购买行数；不是天数，也不是订单数）
-- 评分：对用户级 R、F 分别直接计算 20/40/60/80% 连续分位阈值；不先 dense_rank 再对排名 ntile。
-- R 越小越好，因此 R <= p20 得 5 分，依此类推；F 越大越好，因此 F > p80 得 5 分，依此类推。
-- 离散指标的并列值保留同分、不人为拆开，因此各分数段人数不必恰好各 20%。
-- 四象限：R评分>=4 为高R（更近），F评分>=4 为高F（更频繁）；其他为低。评分1～5，4～5属于高端。

-- @query _build_rf_metrics
CREATE OR REPLACE TEMP TABLE rf_metrics AS
WITH per_user AS (
    SELECT
        user_id,
        count(*) FILTER (WHERE behavior_type = 'pv') AS pv_events,
        count(*) FILTER (WHERE behavior_type = 'buy') AS f_value,
        max(CAST(dt AS DATE)) FILTER (WHERE behavior_type = 'buy') AS last_buy_date
    FROM ub
    GROUP BY user_id
    HAVING count(*) FILTER (WHERE behavior_type = 'buy') > 0
)
SELECT
    user_id,
    CAST(date_diff('day', last_buy_date, DATE '2017-12-04') AS INTEGER) AS r_days,
    f_value,
    pv_events,
    last_buy_date
FROM per_user;

-- @query _build_rf_thresholds
CREATE OR REPLACE TEMP TABLE rf_thresholds AS
SELECT
    quantile_cont(r_days, 0.2) AS r_p20,
    quantile_cont(r_days, 0.4) AS r_p40,
    quantile_cont(r_days, 0.6) AS r_p60,
    quantile_cont(r_days, 0.8) AS r_p80,
    quantile_cont(f_value, 0.2) AS f_p20,
    quantile_cont(f_value, 0.4) AS f_p40,
    quantile_cont(f_value, 0.6) AS f_p60,
    quantile_cont(f_value, 0.8) AS f_p80
FROM rf_metrics;

-- @query _build_rf_scored
CREATE OR REPLACE TEMP TABLE rf_scored AS
WITH thresholds AS (
    SELECT * FROM rf_thresholds
)
SELECT
    m.*,
    CAST(
        CASE
            WHEN m.r_days <= t.r_p20 THEN 5
            WHEN m.r_days <= t.r_p40 THEN 4
            WHEN m.r_days <= t.r_p60 THEN 3
            WHEN m.r_days <= t.r_p80 THEN 2
            ELSE 1
        END AS INTEGER
    ) AS r_score,
    CAST(
        CASE
            WHEN m.f_value > t.f_p80 THEN 5
            WHEN m.f_value > t.f_p60 THEN 4
            WHEN m.f_value > t.f_p40 THEN 3
            WHEN m.f_value > t.f_p20 THEN 2
            ELSE 1
        END AS INTEGER
    ) AS f_score
FROM rf_metrics AS m
CROSS JOIN thresholds AS t;

-- @query _build_rf_segmented
CREATE OR REPLACE TEMP TABLE rf_segmented AS
SELECT
    *,
    CAST(r_score >= 4 AS BOOLEAN) AS high_r_flag,
    CAST(f_score >= 4 AS BOOLEAN) AS high_f_flag,
    CASE
        WHEN r_score >= 4 AND f_score >= 4 THEN 1
        WHEN r_score <= 3 AND f_score >= 4 THEN 2
        WHEN r_score >= 4 AND f_score <= 3 THEN 3
        ELSE 4
    END AS segment_order,
    CASE
        WHEN r_score >= 4 AND f_score >= 4 THEN 'high_r_high_f'
        WHEN r_score <= 3 AND f_score >= 4 THEN 'low_r_high_f'
        WHEN r_score >= 4 AND f_score <= 3 THEN 'high_r_low_f'
        ELSE 'low_r_low_f'
    END AS segment_code,
    CASE
        WHEN r_score >= 4 AND f_score >= 4 THEN '重要价值客户'
        WHEN r_score <= 3 AND f_score >= 4 THEN '重要保持客户'
        WHEN r_score >= 4 AND f_score <= 3 THEN '一般发展客户'
        ELSE '一般挽留客户'
    END AS segment_name
FROM rf_scored;

-- @query rf_scope_overview
SELECT
    DATE '2017-12-04' AS snapshot_date,
    count(*) AS scored_buyers,
    (SELECT count(DISTINCT user_id) FROM ub) - count(*) AS excluded_nonbuyers,
    min(r_days) AS min_r_days,
    max(r_days) AS max_r_days,
    round(avg(r_days), 4) AS mean_r_days,
    min(f_value) AS min_f,
    max(f_value) AS max_f,
    round(avg(f_value), 4) AS mean_f,
    median(f_value) AS median_f,
    sum(f_value) AS total_buy_events,
    sum(pv_events) AS total_pv_events_of_buyers,
    round(avg(pv_events), 2) AS mean_pv_events_per_scored_buyer,
    count(*) FILTER (WHERE pv_events = 0) AS scored_buyers_with_zero_pv
FROM rf_metrics;

-- @query rf_thresholds
SELECT
    r_p20 AS r_days_p20, r_p40 AS r_days_p40, r_p60 AS r_days_p60, r_p80 AS r_days_p80,
    f_p20 AS f_events_p20, f_p40 AS f_events_p40, f_p60 AS f_events_p60, f_p80 AS f_events_p80
FROM rf_thresholds;

-- @query rf_r_score_distribution
SELECT
    r_score,
    count(*) AS users,
    round(100.0 * count(*) / sum(count(*)) OVER (), 4) AS user_share_pct,
    min(r_days) AS min_r_days,
    max(r_days) AS max_r_days,
    round(avg(r_days), 2) AS mean_r_days
FROM rf_scored
GROUP BY r_score
ORDER BY r_score DESC;

-- @query rf_f_score_distribution
SELECT
    f_score,
    count(*) AS users,
    round(100.0 * count(*) / sum(count(*)) OVER (), 4) AS user_share_pct,
    min(f_value) AS min_f,
    max(f_value) AS max_f,
    round(avg(f_value), 2) AS mean_f,
    sum(f_value) AS buy_events
FROM rf_scored
GROUP BY f_score
ORDER BY f_score;

-- @query rf_score_matrix
SELECT
    r_score,
    f_score,
    count(*) AS users,
    round(100.0 * count(*) / sum(count(*)) OVER (), 4) AS user_share_pct
FROM rf_scored
GROUP BY r_score, f_score
ORDER BY r_score DESC, f_score;

-- @query rf_r_days_distribution
SELECT
    r_days,
    count(*) AS users,
    round(100.0 * count(*) / sum(count(*)) OVER (), 4) AS user_share_pct,
    round(avg(f_value), 2) AS mean_f,
    sum(f_value) AS buy_events
FROM rf_metrics
GROUP BY r_days
ORDER BY r_days;

-- @query rf_f_frequency_head
SELECT
    f_value,
    count(*) AS users,
    round(100.0 * count(*) / sum(count(*)) OVER (), 4) AS user_share_pct,
    sum(f_value) AS buy_events
FROM rf_metrics
GROUP BY f_value
ORDER BY f_value
LIMIT 15;

-- @query rf_segment_summary
SELECT
    segment_order,
    segment_code,
    segment_name,
    count(*) AS users,
    round(100.0 * count(*) / sum(count(*)) OVER (), 4) AS user_share_pct,
    round(avg(r_days), 3) AS mean_r_days,
    round(avg(r_score), 2) AS mean_r_score,
    round(avg(f_score), 2) AS mean_f_score,
    round(avg(f_value), 3) AS mean_f,
    median(f_value) AS median_f,
    sum(f_value) AS buy_events,
    round(100.0 * sum(f_value) / sum(sum(f_value)) OVER (), 4) AS buy_event_share_pct,
    round(avg(pv_events), 2) AS mean_pv_events,
    sum(pv_events) AS pv_events,
    round(100.0 * sum(pv_events) / sum(sum(pv_events)) OVER (), 4) AS pv_event_share_pct
FROM rf_segmented
GROUP BY segment_order, segment_code, segment_name
ORDER BY segment_order;

-- @query rf_score_reconciliation
SELECT
    (SELECT count(*) FROM rf_metrics) AS metric_users,
    (SELECT count(*) FROM rf_scored) AS scored_users,
    (SELECT count(*) FROM rf_segmented) AS segmented_users,
    (SELECT count(*) FROM rf_scored WHERE r_score NOT BETWEEN 1 AND 5 OR f_score NOT BETWEEN 1 AND 5) AS invalid_scores,
    (SELECT sum(f_value) FROM rf_metrics) AS metric_buy_events,
    (SELECT sum(f_value) FROM rf_segmented) AS segmented_buy_events,
    (SELECT count(*) FROM ub WHERE behavior_type = 'buy') AS buy_rows_in_ub,
    (SELECT count(DISTINCT user_id) FILTER (WHERE behavior_type = 'buy') FROM ub) AS distinct_buyers_in_ub,
    (SELECT count(*) FROM rf_segmented WHERE high_r_flag AND high_f_flag) AS high_r_high_f_users,
    (SELECT count(*) FROM rf_segmented WHERE high_r_flag) AS high_r_users,
    (SELECT count(*) FROM rf_segmented WHERE high_f_flag) AS high_f_users;
