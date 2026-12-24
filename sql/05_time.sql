-- Stage 5 · 时间习惯
-- 输入：清洗后的 ub（全五列去重，显式北京时间 dt，9 个完整自然日）。
-- 小时与星期均从 dt 提取；24 小时分布的"每日平均"= 总次数 ÷ 9 个观察日。
-- 星期分布不能把各星期几的记录直接相加比较：9 天里周六、周日各出现 2 次，周一至周五只出现 1 次。
-- 因此星期均值 = 该星期几的全部事件数 ÷ 观察窗内该星期几实际出现的日历天数。

-- @query hourly_behavior_distribution
WITH hourly AS (
    SELECT
        CAST(EXTRACT(HOUR FROM dt) AS INTEGER) AS event_hour_beijing,
        behavior_type,
        count(*) AS event_count
    FROM ub
    GROUP BY 1, 2
), observed AS (
    SELECT count(DISTINCT CAST(dt AS DATE)) AS observed_days FROM ub
)
SELECT
    h.event_hour_beijing,
    h.behavior_type,
    h.event_count,
    round(h.event_count * 1.0 / o.observed_days, 2) AS avg_events_per_day,
    round(100.0 * h.event_count / sum(h.event_count) OVER (PARTITION BY h.behavior_type), 4) AS pct_within_behavior,
    round(100.0 * h.event_count / sum(h.event_count) OVER (), 4) AS pct_of_all_events
FROM hourly AS h CROSS JOIN observed AS o
ORDER BY
    CASE h.behavior_type WHEN 'pv' THEN 1 WHEN 'fav' THEN 2 WHEN 'cart' THEN 3 WHEN 'buy' THEN 4 ELSE 5 END,
    h.event_hour_beijing;

-- @query hourly_totals
WITH hourly AS (
    SELECT CAST(EXTRACT(HOUR FROM dt) AS INTEGER) AS event_hour_beijing, count(*) AS event_count
    FROM ub
    GROUP BY 1
), observed AS (
    SELECT count(DISTINCT CAST(dt AS DATE)) AS observed_days FROM ub
)
SELECT
    h.event_hour_beijing,
    h.event_count,
    round(h.event_count * 1.0 / o.observed_days, 2) AS avg_events_per_day,
    round(100.0 * h.event_count / sum(h.event_count) OVER (), 4) AS pct_of_all_events
FROM hourly AS h CROSS JOIN observed AS o
ORDER BY h.event_hour_beijing;

-- @query weekday_behavior_distribution
WITH dates AS (
    SELECT DISTINCT
        CAST(dt AS DATE) AS calendar_date,
        CAST(EXTRACT(ISODOW FROM CAST(dt AS DATE)) AS INTEGER) AS weekday_number,
        dayname(CAST(dt AS DATE)) AS weekday_name
    FROM ub
), calendar AS (
    SELECT weekday_number, weekday_name, count(*) AS calendar_days
    FROM dates
    GROUP BY 1, 2
), grouped AS (
    SELECT
        CAST(EXTRACT(ISODOW FROM CAST(dt AS DATE)) AS INTEGER) AS weekday_number,
        behavior_type,
        count(*) AS total_events
    FROM ub
    GROUP BY 1, 2
)
SELECT
    c.weekday_number,
    c.weekday_name,
    c.calendar_days,
    g.behavior_type,
    g.total_events,
    round(g.total_events * 1.0 / c.calendar_days, 2) AS avg_events_per_calendar_day,
    round(100.0 * g.total_events / sum(g.total_events) OVER (PARTITION BY g.behavior_type), 4) AS pct_within_behavior
FROM grouped AS g
JOIN calendar AS c USING (weekday_number)
ORDER BY c.weekday_number,
    CASE g.behavior_type WHEN 'pv' THEN 1 WHEN 'fav' THEN 2 WHEN 'cart' THEN 3 WHEN 'buy' THEN 4 ELSE 5 END;

-- @query weekday_totals
WITH dates AS (
    SELECT DISTINCT
        CAST(dt AS DATE) AS calendar_date,
        CAST(EXTRACT(ISODOW FROM CAST(dt AS DATE)) AS INTEGER) AS weekday_number,
        dayname(CAST(dt AS DATE)) AS weekday_name
    FROM ub
), calendar AS (
    SELECT weekday_number, weekday_name, count(*) AS calendar_days
    FROM dates
    GROUP BY 1, 2
), grouped AS (
    SELECT
        CAST(EXTRACT(ISODOW FROM CAST(dt AS DATE)) AS INTEGER) AS weekday_number,
        count(*) AS total_events
    FROM ub
    GROUP BY 1
)
SELECT
    c.weekday_number,
    c.weekday_name,
    c.calendar_days,
    g.total_events,
    round(g.total_events * 1.0 / c.calendar_days, 2) AS avg_events_per_calendar_day,
    round(100.0 * g.total_events / sum(g.total_events) OVER (), 4) AS pct_of_total_events
FROM grouped AS g
JOIN calendar AS c USING (weekday_number)
ORDER BY c.weekday_number;

-- @query weekend_weekday_overall
WITH daily AS (
    SELECT
        CAST(dt AS DATE) AS calendar_date,
        CAST(EXTRACT(ISODOW FROM CAST(dt AS DATE)) AS INTEGER) AS weekday_number,
        count(*) AS events
    FROM ub
    GROUP BY 1, 2
), tagged AS (
    SELECT
        CASE WHEN weekday_number IN (6, 7) THEN 'weekend_sat_sun' ELSE 'weekday_mon_fri' END AS day_type,
        events
    FROM daily
)
SELECT
    day_type,
    count(*) AS calendar_days,
    sum(events) AS total_events,
    round(avg(events), 2) AS avg_events_per_calendar_day
FROM tagged
GROUP BY day_type
ORDER BY day_type;

-- @query weekend_weekday_by_behavior
WITH daily_behavior AS (
    SELECT
        CAST(dt AS DATE) AS calendar_date,
        CAST(EXTRACT(ISODOW FROM CAST(dt AS DATE)) AS INTEGER) AS weekday_number,
        behavior_type,
        count(*) AS events
    FROM ub
    GROUP BY 1, 2, 3
), grouped AS (
    SELECT
        CASE WHEN weekday_number IN (6, 7) THEN 'weekend_sat_sun' ELSE 'weekday_mon_fri' END AS day_type,
        behavior_type,
        count(DISTINCT calendar_date) AS calendar_days,
        sum(events) AS total_events,
        avg(events) AS avg_events_per_day
    FROM daily_behavior
    GROUP BY 1, 2
), pivoted AS (
    SELECT
        behavior_type,
        max(calendar_days) FILTER (WHERE day_type = 'weekday_mon_fri') AS weekday_calendar_days,
        max(calendar_days) FILTER (WHERE day_type = 'weekend_sat_sun') AS weekend_calendar_days,
        max(total_events) FILTER (WHERE day_type = 'weekday_mon_fri') AS weekday_events,
        max(total_events) FILTER (WHERE day_type = 'weekend_sat_sun') AS weekend_events,
        max(avg_events_per_day) FILTER (WHERE day_type = 'weekday_mon_fri') AS weekday_avg_events_per_day,
        max(avg_events_per_day) FILTER (WHERE day_type = 'weekend_sat_sun') AS weekend_avg_events_per_day
    FROM grouped
    GROUP BY behavior_type
)
SELECT
    behavior_type,
    weekday_calendar_days,
    weekend_calendar_days,
    weekday_events,
    weekend_events,
    round(weekday_avg_events_per_day, 2) AS weekday_avg_events_per_day,
    round(weekend_avg_events_per_day, 2) AS weekend_avg_events_per_day,
    round(100.0 * (weekend_avg_events_per_day - weekday_avg_events_per_day) / NULLIF(weekday_avg_events_per_day, 0), 2) AS weekend_lift_pct
FROM pivoted
ORDER BY weekday_events DESC, behavior_type;

-- @query weekend_instances_overall
WITH daily AS (
    SELECT CAST(dt AS DATE) AS calendar_date, count(*) AS events
    FROM ub
    GROUP BY 1
)
SELECT
    CASE
        WHEN calendar_date IN (DATE '2017-11-25', DATE '2017-11-26') THEN 'first_weekend'
        WHEN calendar_date IN (DATE '2017-12-02', DATE '2017-12-03') THEN 'last_weekend'
    END AS weekend_instance,
    min(calendar_date) AS start_date,
    max(calendar_date) AS end_date,
    count(*) AS calendar_days,
    sum(events) AS total_events,
    round(avg(events), 2) AS avg_events_per_day
FROM daily
WHERE calendar_date IN (DATE '2017-11-25', DATE '2017-11-26', DATE '2017-12-02', DATE '2017-12-03')
GROUP BY 1
ORDER BY 1;
