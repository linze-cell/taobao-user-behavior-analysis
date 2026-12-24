-- Stage 2 · 清洗并落盘
-- 输入：ub_raw（原始五列，未清洗）。输出：ub（去重后、东八区窗口内、四类合法行为）和 ub.parquet。
-- 顺序固定：全五列 DISTINCT → 转北京时间并过滤窗口 → 校验 behavior_type。
-- 本节所有时间窗边界均为北京时间，窗口左闭右开。

-- @query build_clean_table
CREATE OR REPLACE TABLE ub AS
WITH deduplicated AS (
    SELECT DISTINCT user_id, item_id, category_id, behavior_type, ts
    FROM ub_raw
), localized AS (
    SELECT
        user_id, item_id, category_id, behavior_type, ts,
        timezone('Asia/Shanghai', to_timestamp(ts)) AS dt
    FROM deduplicated
)
SELECT user_id, item_id, category_id, behavior_type, ts, dt
FROM localized
WHERE dt >= TIMESTAMP '2017-11-25 00:00:00'
  AND dt <  TIMESTAMP '2017-12-04 00:00:00'
  AND behavior_type IN ('pv', 'fav', 'cart', 'buy');

-- @query export_parquet
COPY ub TO 'data/clean/ub.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);

-- @query cleaning_bridge
WITH dedup AS (
    SELECT DISTINCT user_id, item_id, category_id, behavior_type, ts
    FROM ub_raw
), converted AS (
    SELECT *, timezone('Asia/Shanghai', to_timestamp(ts)) AS dt
    FROM dedup
), counted AS (
    SELECT
        count(*) AS after_full_row_dedup_rows,
        count(*) FILTER (
            WHERE dt >= TIMESTAMP '2017-11-25 00:00:00'
              AND dt <  TIMESTAMP '2017-12-04 00:00:00'
        ) AS after_dedup_and_window_rows,
        count(*) FILTER (
            WHERE dt >= TIMESTAMP '2017-11-25 00:00:00'
              AND dt <  TIMESTAMP '2017-12-04 00:00:00'
              AND behavior_type IN ('pv', 'fav', 'cart', 'buy')
        ) AS after_all_rules_rows,
        count(*) FILTER (
            WHERE dt >= TIMESTAMP '2017-11-25 00:00:00'
              AND dt <  TIMESTAMP '2017-12-04 00:00:00'
              AND (behavior_type IS NULL OR behavior_type NOT IN ('pv', 'fav', 'cart', 'buy'))
        ) AS invalid_behavior_rows_in_window
    FROM converted
)
SELECT
    (SELECT count(*) FROM ub_raw) AS raw_rows,
    after_full_row_dedup_rows,
    (SELECT count(*) FROM ub_raw) - after_full_row_dedup_rows AS rows_removed_by_dedup,
    after_dedup_and_window_rows,
    after_full_row_dedup_rows - after_dedup_and_window_rows AS rows_removed_by_window_after_dedup,
    after_all_rules_rows,
    invalid_behavior_rows_in_window AS rows_removed_by_validation,
    (SELECT count(*) FROM ub) AS actual_clean_table_rows
FROM counted;

-- @query cleaned_schema
DESCRIBE ub;

-- @query cleaned_summary
SELECT
    count(*) AS cleaned_rows,
    count(DISTINCT CAST(dt AS DATE)) AS active_date_count,
    min(ts) AS min_ts,
    max(ts) AS max_ts,
    min(dt) AS min_dt,
    max(dt) AS max_dt
FROM ub;

-- @query timezone_anchor
SELECT
    timezone('Asia/Shanghai', to_timestamp(1511539200)) AS window_start_beijing,
    timezone('UTC', to_timestamp(1511539200)) AS same_instant_utc;

-- @query behavior_counts_clean
WITH counts AS (
    SELECT behavior_type, count(*) AS event_count
    FROM ub
    GROUP BY behavior_type
)
SELECT
    behavior_type,
    event_count,
    round(100.0 * event_count / sum(event_count) OVER (), 4) AS pct_of_clean_rows
FROM counts
ORDER BY event_count DESC, behavior_type;

-- @query hourly_event_counts
SELECT
    CAST(EXTRACT(HOUR FROM dt) AS INTEGER) AS event_hour_beijing,
    count(*) AS event_count,
    round(100.0 * count(*) / sum(count(*)) OVER (), 4) AS pct_of_clean_rows
FROM ub
GROUP BY 1
ORDER BY 1;

-- @query cleaned_quality_checks
SELECT
    count(*) AS total_rows,
    count(*) FILTER (
        WHERE user_id IS NULL OR item_id IS NULL OR category_id IS NULL
           OR behavior_type IS NULL OR ts IS NULL OR dt IS NULL
    ) AS rows_with_any_null,
    count(*) FILTER (
        WHERE behavior_type IS NULL OR behavior_type NOT IN ('pv', 'fav', 'cart', 'buy')
    ) AS invalid_behavior_rows,
    count(*) FILTER (
        WHERE dt < TIMESTAMP '2017-11-25 00:00:00'
           OR dt >= TIMESTAMP '2017-12-04 00:00:00'
    ) AS rows_outside_window,
    count(*) FILTER (
        WHERE CAST(dt AS DATE) < DATE '2017-11-25'
           OR CAST(dt AS DATE) > DATE '2017-12-03'
    ) AS rows_outside_nine_dates
FROM ub;

-- @query remaining_duplicate_groups
SELECT count(*) AS remaining_duplicate_groups
FROM (
    SELECT user_id, item_id, category_id, behavior_type, ts
    FROM ub
    GROUP BY ALL
    HAVING count(*) > 1
);

-- @query parquet_validation
SELECT
    count(*) AS parquet_rows,
    count(DISTINCT behavior_type) AS behavior_kinds,
    min(ts) AS min_ts,
    max(ts) AS max_ts,
    min(dt) AS min_dt,
    max(dt) AS max_dt,
    count(*) FILTER (WHERE dt IS NULL) AS null_dt_rows
FROM read_parquet('data/clean/ub.parquet');

-- @query dedup_sensitivity
WITH no_dedup AS (
    SELECT user_id, behavior_type
    FROM ub_raw
    WHERE timezone('Asia/Shanghai', to_timestamp(ts)) >= TIMESTAMP '2017-11-25 00:00:00'
      AND timezone('Asia/Shanghai', to_timestamp(ts)) <  TIMESTAMP '2017-12-04 00:00:00'
      AND behavior_type IN ('pv', 'fav', 'cart', 'buy')
), by_caliber AS (
    SELECT
        'primary_dedup' AS caliber,
        count(*) AS row_count,
        count(*) FILTER (WHERE behavior_type = 'pv') AS pv_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'pv') AS pv_users,
        count(*) FILTER (WHERE behavior_type = 'fav') AS fav_events,
        count(*) FILTER (WHERE behavior_type = 'cart') AS cart_events,
        count(*) FILTER (WHERE behavior_type IN ('fav', 'cart')) AS fav_cart_events,
        count(*) FILTER (WHERE behavior_type = 'buy') AS buy_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'buy') AS buy_users,
        count(DISTINCT user_id) AS active_users,
        round(
            100.0 * count(*) FILTER (WHERE behavior_type = 'buy')
            / NULLIF(count(*) FILTER (WHERE behavior_type = 'pv'), 0), 6
        ) AS buy_events_per_100_pv
    FROM ub
    UNION ALL
    SELECT
        'keep_duplicates' AS caliber,
        count(*) AS row_count,
        count(*) FILTER (WHERE behavior_type = 'pv') AS pv_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'pv') AS pv_users,
        count(*) FILTER (WHERE behavior_type = 'fav') AS fav_events,
        count(*) FILTER (WHERE behavior_type = 'cart') AS cart_events,
        count(*) FILTER (WHERE behavior_type IN ('fav', 'cart')) AS fav_cart_events,
        count(*) FILTER (WHERE behavior_type = 'buy') AS buy_events,
        count(DISTINCT user_id) FILTER (WHERE behavior_type = 'buy') AS buy_users,
        count(DISTINCT user_id) AS active_users,
        round(
            100.0 * count(*) FILTER (WHERE behavior_type = 'buy')
            / NULLIF(count(*) FILTER (WHERE behavior_type = 'pv'), 0), 6
        ) AS buy_events_per_100_pv
    FROM no_dedup
)
SELECT *
FROM by_caliber
ORDER BY CASE caliber WHEN 'primary_dedup' THEN 1 ELSE 2 END;
