-- Stage 1 · 原始 CSV 装载与数据画像
-- 运行 build_db.py 会执行 load_raw；其余带名字的查询由 profile_data.py 执行并落表/写报告。
-- 约定：ub_raw 保留原始 5 列，不做类型猜测之外的清洗；时间戳仍是 Unix 秒。

-- @query load_raw
CREATE OR REPLACE TABLE ub_raw AS
SELECT user_id, item_id, category_id, behavior_type, ts
FROM read_csv(
    ?,
    header = false,
    columns = {
        'user_id': 'BIGINT',
        'item_id': 'BIGINT',
        'category_id': 'BIGINT',
        'behavior_type': 'VARCHAR',
        'ts': 'BIGINT'
    },
    delim = ',',
    quote = '',
    escape = '',
    nullstr = ''
);

-- @query dataset_summary
SELECT
    count(*) AS total_rows,
    (SELECT count(*) FROM pragma_table_info('ub_raw')) AS column_count,
    min(ts) AS min_ts,
    max(ts) AS max_ts,
    timezone('Asia/Shanghai', to_timestamp(min(ts))) AS min_ts_beijing,
    timezone('Asia/Shanghai', to_timestamp(max(ts))) AS max_ts_beijing
FROM ub_raw;

-- @query schema
DESCRIBE ub_raw;

-- @query null_counts
SELECT
    count(*) AS total_rows,
    count(*) FILTER (WHERE user_id IS NULL) AS user_id_nulls,
    count(*) FILTER (WHERE item_id IS NULL) AS item_id_nulls,
    count(*) FILTER (WHERE category_id IS NULL) AS category_id_nulls,
    count(*) FILTER (WHERE behavior_type IS NULL) AS behavior_type_nulls,
    count(*) FILTER (WHERE ts IS NULL) AS ts_nulls
FROM ub_raw;

-- @query behavior_counts
WITH counts AS (
    SELECT behavior_type, count(*) AS event_count
    FROM ub_raw
    GROUP BY behavior_type
)
SELECT
    behavior_type,
    event_count,
    round(100.0 * event_count / sum(event_count) OVER (), 4) AS pct_of_all_rows
FROM counts
ORDER BY event_count DESC, behavior_type NULLS LAST;

-- @query unexpected_behavior_count
SELECT count(*) AS unexpected_behavior_rows
FROM ub_raw
WHERE behavior_type IS NULL
   OR behavior_type NOT IN ('pv', 'fav', 'cart', 'buy');

-- @query daily_event_counts
WITH converted AS (
    SELECT CAST(timezone('Asia/Shanghai', to_timestamp(ts)) AS DATE) AS activity_date
    FROM ub_raw
)
SELECT
    activity_date,
    dayname(activity_date) AS weekday_name,
    count(*) AS event_count,
    round(100.0 * count(*) / sum(count(*)) OVER (), 4) AS pct_of_all_rows
FROM converted
GROUP BY activity_date
ORDER BY activity_date;

-- @query window_time_bounds_raw
WITH converted AS (
    SELECT ts, timezone('Asia/Shanghai', to_timestamp(ts)) AS dt
    FROM ub_raw
)
SELECT
    count(*) FILTER (
        WHERE dt >= TIMESTAMP '2017-11-25 00:00:00'
          AND dt <  TIMESTAMP '2017-12-04 00:00:00'
    ) AS raw_rows_in_window,
    min(ts) FILTER (
        WHERE dt >= TIMESTAMP '2017-11-25 00:00:00'
          AND dt <  TIMESTAMP '2017-12-04 00:00:00'
    ) AS min_ts_in_window,
    max(ts) FILTER (
        WHERE dt >= TIMESTAMP '2017-11-25 00:00:00'
          AND dt <  TIMESTAMP '2017-12-04 00:00:00'
    ) AS max_ts_in_window,
    timezone('Asia/Shanghai', to_timestamp(min(ts) FILTER (
        WHERE dt >= TIMESTAMP '2017-11-25 00:00:00'
          AND dt <  TIMESTAMP '2017-12-04 00:00:00'
    ))) AS min_dt_beijing_in_window,
    timezone('Asia/Shanghai', to_timestamp(max(ts) FILTER (
        WHERE dt >= TIMESTAMP '2017-11-25 00:00:00'
          AND dt <  TIMESTAMP '2017-12-04 00:00:00'
    ))) AS max_dt_beijing_in_window
FROM converted;

-- @query window_daily_counts
WITH converted AS (
    SELECT timezone('Asia/Shanghai', to_timestamp(ts)) AS dt
    FROM ub_raw
)
SELECT
    CAST(dt AS DATE) AS activity_date,
    dayname(CAST(dt AS DATE)) AS weekday_name,
    count(*) AS event_count,
    round(100.0 * count(*) / sum(count(*)) OVER (), 4) AS pct_of_all_raw_rows
FROM converted
WHERE dt >= TIMESTAMP '2017-11-25 00:00:00'
  AND dt <  TIMESTAMP '2017-12-04 00:00:00'
GROUP BY ALL
ORDER BY activity_date;

-- @query _build_duplicate_groups
CREATE OR REPLACE TEMP TABLE duplicate_groups AS
SELECT
    user_id, item_id, category_id, behavior_type, ts,
    count(*) AS copies
FROM ub_raw
GROUP BY ALL
HAVING count(*) > 1;

-- @query duplicate_summary
SELECT
    COALESCE(sum(copies - 1), 0)::BIGINT AS redundant_rows,
    COALESCE(sum(copies), 0)::BIGINT AS rows_in_duplicate_groups,
    count(*)::BIGINT AS duplicate_groups
FROM duplicate_groups;

-- @query duplicate_users
SELECT count(DISTINCT r.user_id) AS users_in_duplicate_groups
FROM ub_raw AS r
SEMI JOIN duplicate_groups AS g
  ON r.user_id = g.user_id
 AND r.item_id = g.item_id
 AND r.category_id = g.category_id
 AND r.behavior_type = g.behavior_type
 AND r.ts = g.ts;

-- @query duplicate_by_behavior
SELECT
    behavior_type,
    count(*) AS duplicate_groups,
    sum(copies - 1) AS redundant_rows,
    sum(copies) AS rows_in_duplicate_groups,
    count(DISTINCT user_id) AS users_in_groups_of_this_behavior
FROM duplicate_groups
GROUP BY behavior_type
ORDER BY redundant_rows DESC, behavior_type;

-- @query duplicate_examples
SELECT user_id, item_id, category_id, behavior_type, ts, copies
FROM duplicate_groups
ORDER BY copies DESC, ts, user_id, item_id
LIMIT 10;

-- @query window_counts_raw
WITH converted AS (
    SELECT timezone('Asia/Shanghai', to_timestamp(ts)) AS dt
    FROM ub_raw
)
SELECT
    count(*) FILTER (WHERE dt < TIMESTAMP '2017-11-25 00:00:00') AS before_window_rows,
    count(*) FILTER (WHERE dt >= TIMESTAMP '2017-12-04 00:00:00') AS after_window_rows,
    count(*) FILTER (
        WHERE dt < TIMESTAMP '2017-11-25 00:00:00'
           OR dt >= TIMESTAMP '2017-12-04 00:00:00'
    ) AS outside_window_rows,
    count(*) FILTER (
        WHERE dt >= TIMESTAMP '2017-11-25 00:00:00'
          AND dt <  TIMESTAMP '2017-12-04 00:00:00'
    ) AS inside_window_rows
FROM converted;

-- @query cleaning_counts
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
        ) AS final_rows_after_all_filters,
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
    after_full_row_dedup_rows - after_dedup_and_window_rows AS rows_removed_by_dedup_and_window,
    final_rows_after_all_filters,
    invalid_behavior_rows_in_window
FROM counted;
