-- Stage 4 · 转化漏斗：事件级对账、用户级主口径、严格时序与 24 小时窗口对照
-- 输入：清洗后的 ub（去重；北京时间；四类合法行为）。
-- 所有"用户"均为 user_id 去重计数；所有时间比较基于北京时间 dt。
--
-- 口径摘要：
-- 1) 事件级（仿原文对账）：pv 事件数 → fav+cart 事件数 → buy 事件数。单位是事件条数，不是同一批用户。
-- 2) 用户级宽松漏斗（主口径，不要求顺序）：
--      S1 有过 pv 的用户
--      S2 S1 中任意时间有过 fav 或 cart 的用户
--      S3 S2 中任意时间有过 buy 的用户
--    额外报告：S1 中任意时间有过 buy 的用户数、其中从未 fav/cart 的直接购买用户数。
-- 3) 严格时序漏斗（全 9 天）：存在 pv 时间 < fav/cart 时间 < buy 时间，全部落在窗口内。
--    只统计满足路径的用户，不把漏步用户补进下一步。
-- 4) 24 小时敏感性：以每个用户在观察期内第一次 pv 的时刻为起点，兴趣与购买都必须在
--    起点之后且不晚于起点 + 24 小时；相邻步骤仍要求严格递增的秒级时间戳。
--    pv 与 fav/cart 同一秒不算"之后"（保守处理时间并列）。

-- @query _build_user_funnel
CREATE OR REPLACE TEMP TABLE user_funnel AS
WITH base AS (
    SELECT
        user_id,
        count(*) FILTER (WHERE behavior_type = 'pv') > 0 AS has_pv,
        count(*) FILTER (WHERE behavior_type IN ('fav', 'cart')) > 0 AS has_interest,
        count(*) FILTER (WHERE behavior_type = 'buy') > 0 AS has_buy,
        min(dt) FILTER (WHERE behavior_type = 'pv') AS first_pv_dt
    FROM ub
    GROUP BY user_id
), with_interest AS (
    SELECT
        b.*,
        min(i.dt) FILTER (WHERE i.dt > b.first_pv_dt) AS first_interest_after_pv
    FROM base AS b
    LEFT JOIN (
        SELECT user_id, dt
        FROM ub
        WHERE behavior_type IN ('fav', 'cart')
    ) AS i
      ON b.user_id = i.user_id
    GROUP BY ALL
), with_buy AS (
    SELECT
        wi.*,
        min(bu.dt) FILTER (WHERE bu.dt > wi.first_interest_after_pv) AS first_buy_after_interest
    FROM with_interest AS wi
    LEFT JOIN (
        SELECT user_id, dt
        FROM ub
        WHERE behavior_type = 'buy'
    ) AS bu
      ON wi.user_id = bu.user_id
    GROUP BY ALL
)
SELECT
    *,
    first_pv_dt + INTERVAL 24 HOUR AS first_pv_plus_24h_dt,
    first_interest_after_pv IS NOT NULL AS reached_interest_after_pv,
    first_buy_after_interest IS NOT NULL AS completed_strict,
    first_interest_after_pv <= first_pv_dt + INTERVAL 24 HOUR AS reached_interest_within24h,
    first_buy_after_interest <= first_pv_dt + INTERVAL 24 HOUR AS completed_strict_within24h
FROM with_buy;

-- @query event_level_ratios
WITH events AS (
    SELECT
        count(*) FILTER (WHERE behavior_type = 'pv') AS pv_events,
        count(*) FILTER (WHERE behavior_type = 'fav') AS fav_events,
        count(*) FILTER (WHERE behavior_type = 'cart') AS cart_events,
        count(*) FILTER (WHERE behavior_type IN ('fav', 'cart')) AS interest_events,
        count(*) FILTER (WHERE behavior_type = 'buy') AS buy_events
    FROM ub
)
SELECT
    pv_events,
    fav_events,
    cart_events,
    interest_events,
    buy_events,
    round(100.0 * interest_events / NULLIF(pv_events, 0), 4) AS interest_to_pv_event_pct,
    round(100.0 * buy_events / NULLIF(interest_events, 0), 4) AS buy_to_interest_event_pct,
    round(100.0 * buy_events / NULLIF(pv_events, 0), 4) AS buy_to_pv_event_pct
FROM events;

-- @query user_level_loose
WITH counts AS (
    SELECT
        count(*) FILTER (WHERE has_pv) AS pv_users,
        count(*) FILTER (WHERE has_pv AND has_interest) AS pv_interest_users,
        count(*) FILTER (WHERE has_pv AND has_interest AND has_buy) AS loose_complete_users,
        count(*) FILTER (WHERE has_pv AND has_buy) AS pv_any_buy_users,
        count(*) FILTER (WHERE has_pv AND NOT has_interest) AS pv_no_interest_users,
        count(*) FILTER (WHERE has_pv AND has_buy AND NOT has_interest) AS pv_direct_buy_users,
        count(*) FILTER (WHERE has_pv AND has_interest AND NOT has_buy) AS pv_interest_no_buy_users,
        count(*) FILTER (WHERE NOT has_pv AND has_buy) AS buyers_without_pv,
        count(*) AS all_active_users,
        count(*) FILTER (WHERE has_buy) AS all_buyer_users
    FROM user_funnel
)
SELECT
    *,
    round(100.0 * pv_interest_users / NULLIF(pv_users, 0), 4) AS interest_rate_from_pv_pct,
    round(100.0 * loose_complete_users / NULLIF(pv_interest_users, 0), 4) AS buy_rate_given_pv_and_interest_pct,
    round(100.0 * loose_complete_users / NULLIF(pv_users, 0), 4) AS overall_conversion_pct,
    round(100.0 * pv_any_buy_users / NULLIF(pv_users, 0), 4) AS any_buy_rate_from_pv_pct,
    round(100.0 * pv_direct_buy_users / NULLIF(pv_any_buy_users, 0), 4) AS direct_buy_share_of_pv_buyers_pct
FROM counts;

-- @query strict_funnel_full
WITH counts AS (
    SELECT
        count(*) FILTER (WHERE has_pv) AS stage1_pv_users,
        count(*) FILTER (WHERE reached_interest_after_pv) AS stage2_pv_then_interest_users,
        count(*) FILTER (WHERE completed_strict) AS stage3_pv_then_interest_then_buy_users
    FROM user_funnel
)
SELECT
    *,
    stage1_pv_users - stage2_pv_then_interest_users AS lost_pv_to_interest_users,
    stage2_pv_then_interest_users - stage3_pv_then_interest_then_buy_users AS lost_interest_to_buy_users,
    stage1_pv_users - stage3_pv_then_interest_then_buy_users AS total_lost_users,
    round(100.0 * stage2_pv_then_interest_users / NULLIF(stage1_pv_users, 0), 4) AS step1_conversion_pct,
    round(100.0 * stage3_pv_then_interest_then_buy_users / NULLIF(stage2_pv_then_interest_users, 0), 4) AS step2_conversion_pct,
    round(100.0 * stage3_pv_then_interest_then_buy_users / NULLIF(stage1_pv_users, 0), 4) AS overall_conversion_pct,
    round(100.0 * (stage1_pv_users - stage2_pv_then_interest_users) / NULLIF(stage1_pv_users, 0), 4) AS step1_drop_pct,
    round(100.0 * (stage2_pv_then_interest_users - stage3_pv_then_interest_then_buy_users) / NULLIF(stage2_pv_then_interest_users, 0), 4) AS step2_drop_pct,
    round(100.0 * (stage1_pv_users - stage3_pv_then_interest_then_buy_users) / NULLIF(stage1_pv_users, 0), 4) AS overall_drop_pct
FROM counts;

-- @query strict_funnel_24h
WITH counts AS (
    SELECT
        count(*) FILTER (WHERE has_pv) AS stage1_pv_users,
        count(*) FILTER (WHERE reached_interest_within24h) AS stage2_pv_then_interest_within24h_users,
        count(*) FILTER (WHERE completed_strict_within24h) AS stage3_pv_then_interest_then_buy_within24h_users
    FROM user_funnel
)
SELECT
    *,
    stage1_pv_users - stage2_pv_then_interest_within24h_users AS lost_pv_to_interest_users,
    stage2_pv_then_interest_within24h_users - stage3_pv_then_interest_then_buy_within24h_users AS lost_interest_to_buy_users,
    stage1_pv_users - stage3_pv_then_interest_then_buy_within24h_users AS total_lost_users,
    round(100.0 * stage2_pv_then_interest_within24h_users / NULLIF(stage1_pv_users, 0), 4) AS step1_conversion_pct,
    round(100.0 * stage3_pv_then_interest_then_buy_within24h_users / NULLIF(stage2_pv_then_interest_within24h_users, 0), 4) AS step2_conversion_pct,
    round(100.0 * stage3_pv_then_interest_then_buy_within24h_users / NULLIF(stage1_pv_users, 0), 4) AS overall_conversion_pct,
    round(100.0 * (stage1_pv_users - stage2_pv_then_interest_within24h_users) / NULLIF(stage1_pv_users, 0), 4) AS step1_drop_pct,
    round(100.0 * (stage2_pv_then_interest_within24h_users - stage3_pv_then_interest_then_buy_within24h_users) / NULLIF(stage2_pv_then_interest_within24h_users, 0), 4) AS step2_drop_pct,
    round(100.0 * (stage1_pv_users - stage3_pv_then_interest_then_buy_within24h_users) / NULLIF(stage1_pv_users, 0), 4) AS overall_drop_pct
FROM counts;

-- @query funnel_order_and_window_sensitivity
WITH counts AS (
    SELECT
        count(*) FILTER (WHERE has_pv AND has_interest AND has_buy) AS loose_complete_users,
        count(*) FILTER (WHERE completed_strict) AS strict_full_users,
        count(*) FILTER (WHERE completed_strict_within24h) AS strict_24h_users,
        count(*) FILTER (WHERE has_pv AND has_interest AND has_buy AND NOT completed_strict) AS loose_but_not_strict_users,
        count(*) FILTER (
            WHERE has_pv AND has_interest AND has_buy AND NOT completed_strict
              AND first_interest_after_pv IS NULL
        ) AS no_interest_strictly_after_first_pv_users,
        count(*) FILTER (
            WHERE has_pv AND has_interest AND has_buy AND NOT completed_strict
              AND first_interest_after_pv IS NOT NULL
        ) AS no_buy_strictly_after_eligible_interest_users,
        count(*) FILTER (WHERE completed_strict AND NOT completed_strict_within24h) AS strict_full_but_after_24h_users,
        count(*) FILTER (WHERE has_pv AND has_buy AND NOT has_interest) AS pv_direct_buy_users,
        count(*) FILTER (WHERE has_pv AND has_buy) AS pv_any_buy_users
    FROM user_funnel
)
SELECT
    *,
    round(100.0 * loose_but_not_strict_users / NULLIF(loose_complete_users, 0), 4) AS loose_but_not_strict_share_pct,
    round(100.0 * strict_full_but_after_24h_users / NULLIF(strict_full_users, 0), 4) AS strict_after_24h_share_pct,
    round(100.0 * pv_direct_buy_users / NULLIF(pv_any_buy_users, 0), 4) AS direct_buy_share_of_pv_buyers_pct
FROM counts;

-- @query funnel_totals_check
SELECT
    (SELECT count(*) FROM user_funnel) AS users_in_path_table,
    (SELECT count(DISTINCT user_id) FROM ub) AS distinct_users_in_ub,
    (SELECT count(*) FROM user_funnel WHERE has_pv) AS pv_users,
    (SELECT count(DISTINCT user_id) FILTER (WHERE behavior_type = 'pv') FROM ub) AS pv_users_direct_from_ub,
    (SELECT count(*) FROM user_funnel WHERE has_buy) AS buyer_users,
    (SELECT count(DISTINCT user_id) FILTER (WHERE behavior_type = 'buy') FROM ub) AS buyer_users_direct_from_ub;
