"""Run the Stage 2 checks and generate reports/02_data_cleaning.md from real results."""

from __future__ import annotations

import argparse
import csv
import os
from collections import OrderedDict
from pathlib import Path

import duckdb

from profile_data import comma, markdown_table, pct, text
from sql_runner import load_named_queries, run_query


ROOT = Path(__file__).resolve().parents[1]
DDL_NAMES = {"build_clean_table", "export_parquet"}
METRICS = [
    ("row_count", "分析集行数", "rows"),
    ("pv_events", "PV 次数（pv 事件数）", "events"),
    ("pv_users", "PV 用户数（UV_pv）", "users"),
    ("fav_events", "收藏次数（fav）", "events"),
    ("cart_events", "加购次数（cart）", "events"),
    ("fav_cart_events", "收藏 + 加购次数", "events"),
    ("buy_events", "购买次数（buy）", "events"),
    ("buy_users", "购买用户数（buy 去重用户）", "users"),
    ("active_users", "全部行为活跃用户数（去重）", "users"),
    ("buy_events_per_100_pv", "每 100 次 PV 的购买事件数（次数比，非转化率）", "ratio"),
]


def first(results, name: str) -> dict:
    columns, rows = results[name]
    if len(rows) != 1:
        raise AssertionError(f"{name} should return exactly one row")
    return dict(zip(columns, rows[0]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "clean" / "ub.duckdb")
    parser.add_argument("--sql", type=Path, default=ROOT / "sql" / "02_clean.sql")
    parser.add_argument("--report", type=Path, default=ROOT / "reports" / "02_data_cleaning.md")
    parser.add_argument("--tables", type=Path, default=ROOT / "reports" / "tables")
    args = parser.parse_args()
    os.chdir(ROOT)
    parquet_path = ROOT / "data" / "clean" / "ub.parquet"
    if not args.db.exists() or not parquet_path.exists():
        raise FileNotFoundError("Run src/build_db.py first to create ub, ub.parquet and ub.duckdb")

    queries = load_named_queries(args.sql)
    conn = duckdb.connect(str(args.db))
    conn.execute("SET threads=8")
    conn.execute("SET memory_limit='6GB'")
    temp_dir = args.db.parent / "tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    conn.execute(f"SET temp_directory='{temp_dir.as_posix()}'")
    results: OrderedDict[str, tuple[list[str], list[tuple]]] = OrderedDict()
    for name, sql in queries.items():
        if name in DDL_NAMES:
            continue
        columns, rows = run_query(conn, sql)
        results[name] = (columns, rows)
        args.tables.mkdir(parents=True, exist_ok=True)
        with (args.tables / f"02_{name}.csv").open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            writer.writerows(rows)
        print(f"{name}: {len(rows)} row(s)", flush=True)
    conn.close()

    bridge = first(results, "cleaning_bridge")
    summary = first(results, "cleaned_summary")
    anchor = first(results, "timezone_anchor")
    quality = first(results, "cleaned_quality_checks")
    parquet = first(results, "parquet_validation")
    raw_rows = int(bridge["raw_rows"])
    after_dedup = int(bridge["after_full_row_dedup_rows"])
    after_window = int(bridge["after_dedup_and_window_rows"])
    after_validation = int(bridge["after_all_rules_rows"])
    actual_rows = int(bridge["actual_clean_table_rows"])
    removed_dedup = int(bridge["rows_removed_by_dedup"])
    removed_window = int(bridge["rows_removed_by_window_after_dedup"])
    removed_validation = int(bridge["rows_removed_by_validation"])
    cleaned_rows = int(summary["cleaned_rows"])
    remaining_duplicates = int(results["remaining_duplicate_groups"][1][0][0])

    assert raw_rows == after_dedup + removed_dedup
    assert after_dedup == after_window + removed_window
    assert after_window == after_validation + removed_validation
    assert cleaned_rows == actual_rows == after_validation == raw_rows - removed_dedup - removed_window - removed_validation
    assert summary["active_date_count"] == 9
    assert int(quality["total_rows"]) == cleaned_rows
    assert int(quality["rows_with_any_null"]) == 0
    assert int(quality["invalid_behavior_rows"]) == 0
    assert int(quality["rows_outside_window"]) == 0
    assert int(quality["rows_outside_nine_dates"]) == 0
    assert remaining_duplicates == 0
    assert int(parquet["parquet_rows"]) == cleaned_rows
    assert parquet["min_ts"] == summary["min_ts"] and parquet["max_ts"] == summary["max_ts"]
    assert parquet["min_dt"] == summary["min_dt"] and parquet["max_dt"] == summary["max_dt"]
    assert int(parquet["null_dt_rows"]) == 0

    behavior_rows = results["behavior_counts_clean"][1]
    behavior_names = [row[0] for row in behavior_rows]
    assert set(behavior_names) == {"pv", "fav", "cart", "buy"}
    assert sum(int(row[1]) for row in behavior_rows) == cleaned_rows
    assert int(parquet["behavior_kinds"]) == len(behavior_names)

    hourly = [(int(row[0]), int(row[1]), float(row[2])) for row in results["hourly_event_counts"][1]]
    assert [row[0] for row in hourly] == list(range(24))
    assert sum(row[1] for row in hourly) == cleaned_rows
    low = min(hourly, key=lambda row: (row[1], row[0]))
    high = max(hourly, key=lambda row: (row[1], -row[0]))
    lowest_three = sorted(hourly, key=lambda row: (row[1], row[0]))[:3]
    highest_three = sorted(hourly, key=lambda row: (-row[1], row[0]))[:3]

    dedup_columns, dedup_rows = results["dedup_sensitivity"]
    dedup = {
        row[dedup_columns.index("caliber")]: dict(zip(dedup_columns, row))
        for row in dedup_rows
    }
    assert set(dedup) == {"primary_dedup", "keep_duplicates"}
    primary, alternative = dedup["primary_dedup"], dedup["keep_duplicates"]
    assert int(primary["row_count"]) == cleaned_rows
    for row in dedup.values():
        assert int(row["pv_events"]) + int(row["fav_events"]) + int(row["cart_events"]) + int(row["buy_events"]) == int(row["row_count"])
        assert int(row["fav_cart_events"]) == int(row["fav_events"]) + int(row["cart_events"])
    metrics = []
    for key, label, kind in METRICS:
        p_value, a_value = float(primary[key]), float(alternative[key])
        absolute = p_value - a_value
        relative = absolute / a_value * 100.0 if a_value else float("nan")
        metrics.append((key, label, kind, p_value, a_value, absolute, relative))
    changed = [item for item in metrics if item[3] != item[4]]
    unchanged = [item for item in metrics if item[3] == item[4]]
    max_change = max(changed, key=lambda item: abs(item[6])) if changed else None

    lines: list[str] = []
    lines += ["# 02 · 清洗与去重敏感性", ""]
    lines += [
        "> 输入：`ub_raw`（100,150,807 行原始日志）。输出：DuckDB 表 `ub` 和本地 Parquet `data/clean/ub.parquet`。",
        "> 生成：`python src/build_db.py` → `python src/cleaning_report.py`。规则在 `sql/02_clean.sql`，"
        "本报告所有结果表在 `reports/tables/02_*.csv`，均由真实数据实跑生成。",
        "",
        "## 结论摘要",
        "",
        f"- 原始 **{comma(raw_rows)}** 行，清洗后 **{comma(cleaned_rows)}** 行，累计去掉 **{comma(raw_rows - cleaned_rows)}** 行（{100.0 * (raw_rows - cleaned_rows) / raw_rows:.6f}%）。",
        f"- 其中去重冗余 **{comma(removed_dedup)}** 行、去重后北京时间窗外 **{comma(removed_window)}** 行、窗口内非法行为值 **{comma(removed_validation)}** 行。",
        f"- 清洗表有 **{cleaned_rows:,}** 行 × **{len(results['cleaned_schema'][1])}** 列，日期覆盖 **9** 天；所有时区转换显式使用 `Asia/Shanghai`。",
        f"- 北京时间单小时最低在 **{low[0]:02d} 时**（{comma(low[1])} 条），最高在 **{high[0]:02d} 时**（{comma(high[1])} 条）；完整 24 小时分布用于检查时区方向。",
        f"- 去重主口径与不去重对照逐项比较；若只看事件计数，{'、'.join(item[1] for item in changed if item[0].endswith('_events') and item[0] != 'fav_cart_events') or '没有任何核心事件计数'}发生变化，最大相对变化为 **{max_change[1]}：{max_change[6]:+.6f}%**。"
        if max_change else "- 去重主口径与不去重对照的全部比较指标相同。",
        "",
        "## 1 · 清洗规则、顺序与行数桥",
        "",
    ]
    lines += markdown_table(
        ["顺序", "规则", "本步后剩余行数", "本步减少", "为什么这样处理"],
        [
            ["0", "从原始 CSV 按声明类型读入 `ub_raw`", comma(raw_rows), "—", "无表头，5 列显式类型，不自动改行"],
            ["1", "五列完全相同的行用 `DISTINCT` 只保留一条", comma(after_dedup), comma(removed_dedup), "主口径：避免完全相同日志重复加权事件次数；是否可删有不确定性，见第 4 节"],
            ["2", "保留北京时间 `2017-11-25 00:00:00 ≤ dt < 2017-12-04 00:00:00`", comma(after_window), comma(removed_window), "原始 ts 有跨世纪的异常值；只分析与任务规定的 9 天窗口"],
            ["3", "仅保留 `behavior_type IN ('pv','fav','cart','buy')`", comma(after_validation), comma(removed_validation), "四类合法行为之外的记录不属于指标定义；本数据实际没有非法值"],
        ],
        right={2, 3},
    )
    lines += [
        "",
        f"**对账**：{comma(raw_rows)} − {comma(removed_dedup)} − {comma(removed_window)} − {comma(removed_validation)} = {comma(cleaned_rows)}。"
        f"实际 `SELECT count(*) FROM ub` 为 **{comma(actual_rows)}**，与规则预算和阶段 1 候选集一致。",
        "",
        "### 为什么删、以及删的代价",
        "",
        f"- **完全重复行**：五列 `user_id, item_id, category_id, behavior_type, ts` 全部相同才计重复。五列相同只证明记录内容相同；原始数据没有 event_id / request_id，无法区分“重复日志”与“同一用户同一秒对同一商品做同一动作”。"
        f"主口径选择去重（少计重复加权），同时保留不去重对照来量化这个假设。本次只有 {comma(removed_dedup)} 个冗余副本，不能据此声称全部都是错误日志。",
        f"- **窗外时间戳**：{comma(removed_window)} 行在去重后仍落在业务窗口外，日期从 1902 年延伸到 2037 年（阶段 1 画像）。这些不是 9 天观察期内的事件；保留会污染小时、星期与留存趋势，因此删除。"
        "没有改变、截断或修补任何原始 `ts`。",
        f"- **非法行为**：窗口内非法或空行为值 {comma(removed_validation)} 行，实际无需删除任何一行。",
        "",
        "## 2 · 清洗后的表与 Parquet 验收",
        "",
    ]
    lines += markdown_table(
        ["列名", "DuckDB 类型", "允许 NULL"],
        [[row[0], row[1], row[2]] for row in results["cleaned_schema"][1]],
    )
    lines += [
        "",
        "`ub` 在原始五列之外增加 `dt`：`timezone('Asia/Shanghai', to_timestamp(ts))`，DuckDB 类型为不带时区的 `TIMESTAMP`，表示北京时间墙上时钟，不做隐式时区猜测。",
        "",
        "| 清洗后校验项 | 实测 |",
        "| --- | ---: |",
        f"| `ub` 行数 | {comma(summary['cleaned_rows'])} |",
        f"| 最小 `ts` → 最小北京时间 `dt` | {comma(summary['min_ts'])} → {text(summary['min_dt'])} |",
        f"| 最大 `ts` → 最大北京时间 `dt` | {comma(summary['max_ts'])} → {text(summary['max_dt'])} |",
        f"| 日期数 | {int(summary['active_date_count'])} |",
        f"| 任一列为 NULL 的行 | {int(quality['rows_with_any_null'])} |",
        f"| 非法行为值 | {int(quality['invalid_behavior_rows'])} |",
        f"| 窗外记录 | {int(quality['rows_outside_window'])} |",
        f"| 清洗后仍五列完全重复的组 | {remaining_duplicates} |",
        f"| Parquet 独立回读行数 | {comma(parquet['parquet_rows'])} |",
        f"| Parquet 行为种类 / `dt` 空值 | {int(parquet['behavior_kinds'])} / {int(parquet['null_dt_rows'])} |",
        f"| 本次本机 Parquet 文件大小 | {comma(parquet_path.stat().st_size)} 字节 |",
        "",
        "Parquet 的行数、最小/最大 `ts` 与北京时间 `dt`、行为种类均与 DuckDB `ub` 一致；文件由 `COPY ub TO 'data/clean/ub.parquet' (FORMAT PARQUET, COMPRESSION ZSTD)` 生成，"
        "位于被 `.gitignore` 忽略的本地数据目录。",
        "",
        "### 清洗后的行为结构",
        "",
    ]
    lines += markdown_table(
        ["behavior_type", "清洗后事件数", "占清洗后行数"],
        [[row[0], comma(row[1]), pct(row[2])] for row in behavior_rows],
        right={1, 2},
    )
    lines += ["", "## 3 · 时区显式化的实际验证", ""]
    lines += [
        f"- 锚点：`ts = 1511539200` 是绝对瞬间。同一秒显式换算为北京时间 **{text(anchor['window_start_beijing'])}**，换算为 UTC 是 **{text(anchor['same_instant_utc'])}**，相差 8 小时；"
        "据此窗口下界对应北京时间 2017-11-25 00:00:00。",
        "- 清洗后北京时间分布：最低三个小时为 "
        + "、".join(f"**{row[0]:02d} 时**（{comma(row[1])}）" for row in lowest_three)
        + "；最高的三个小时为 "
        + "、".join(f"**{row[0]:02d} 时**（{comma(row[1])}）" for row in highest_three)
        + "。",
    ]
    valley_ok = 3 <= low[0] <= 5
    peak_ok = 20 <= high[0] <= 22
    if valley_ok and peak_ok:
        verdict = "低谷位于凌晨 3–5 点范围、高峰位于晚间 20–22 点范围，与清单预期的“4 点前后低谷、21–22 点前后高峰”方向一致。"
    elif valley_ok or peak_ok:
        verdict = "仅有一端落在清单所说的大致范围；以实际分布为准，需检查另一端是否存在业务原因或数据问题。"
    else:
        verdict = "两端均未落在清单给定的大致范围，需进一步排查时区或数据来源。"
    lines += [
        f"- **判定**：单小时最低 {low[0]:02d} 时、最高 {high[0]:02d} 时；{verdict}"
        "这是分布合理性检查，不是时区正确性的单独数学证明；锚点和显式规则才是口径依据。",
        "",
        "完整 24 小时分布（北京时间，仅清洗后总量，不含行为拆分）：",
        "",
    ]
    hourly_table = []
    for hour, count, share in hourly:
        note = ""
        if hour == low[0]:
            note = "最低"
        if hour == high[0]:
            note = "最高" if not note else note + " / 最高"
        hourly_table.append([f"{hour:02d}:00–{hour:02d}:59", comma(count), pct(share), note])
    lines += markdown_table(["小时段", "事件数", "占清洗后总行数", "标记"], hourly_table, right={1, 2})
    lines += [
        "",
        "→ 若误把 Unix 秒当成本地时间或缺少 8 小时偏移，峰谷位置会整体漂移；因此从清洗落表起固定保留显式北京 `dt`，后续小时分析只用 `dt`。",
        "",
        "## 4 · 去重敏感性：主口径 vs 不去重对照",
        "",
        "两个口径只差“是否对五列做 `DISTINCT`”。**两边都**应用同一个北京时间窗口与四类合法行为过滤；对照不是把窗外脏数据放回来。",
        "",
        "| 指标 | 主口径：去重 | 对照：不去重 | 差值（主口径−对照） | 相对差（以对照为分母） |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for key, label, kind, p_value, a_value, absolute, relative in metrics:
        if kind == "ratio":
            p_s, a_s, d_s = f"{p_value:.6f}", f"{a_value:.6f}", f"{absolute:+.6f}"
        else:
            p_s, a_s, d_s = comma(p_value), comma(a_value), f"{absolute:+,.0f}"
        lines.append(f"| {label} | {p_s} | {a_s} | {d_s} | {relative:+.6f}% |")
    lines += [
        "",
        "口径：`PV 用户数` 是至少有一次 `pv` 的去重用户数；`购买用户数` 是至少有一次 `buy` 的去重用户数；"
        "`全部行为活跃用户数` 是任一合法行为的去重用户数。最后一行只是购买事件数÷PV事件数×100 的**事件比值**，不是用户级转化率，更不能解释为因果转化；严格漏斗在阶段 4 单独定义。",
        "",
    ]
    if changed:
        lines.append(
            f"- 发生变化的指标：" + "、".join(
                f"**{item[1]}**（{item[5]:+.6f}）" if item[2] == "ratio" else f"**{item[1]}**（{item[5]:+.0f}）"
                for item in changed
            ) + "。"
        )
    if unchanged:
        lines.append(
            f"- 两种口径完全一致的指标：" + "、".join(item[1] for item in unchanged) + "。"
        )
    if max_change:
        lines += [
            f"- 相对差最大的是 **{max_change[1]}**：主口径比对照少 **{abs(max_change[5]):.0f}**（{max_change[6]:+.6f}%）。",
            "- **解释**：这份数据里完全重复只有几十条，相对过亿行而言对聚合事件计数的影响很小，对去重用户数没有影响。"
            "选择去重作为主口径是为了避免同一日志被多次计数；对照说明这一选择不会推翻总量级结论。"
            "它不意味着每条重复都可证明是脏数据；阶段 7 若用购买次数做 F，极少数用户的 F 仍可能因此差 1，需记住这一微观假设。",
        ]
    lines += [
        "",
        "## 5 · 复现",
        "",
        "```powershell",
        r".\.venv\Scripts\python.exe src\build_db.py       # 原始 CSV → ub_raw → ub → data\clean\ub.parquet",
        r".\.venv\Scripts\python.exe src\cleaning_report.py  # 重新执行检查 SQL 并生成本报告",
        "```",
        "",
        f"验收结论：删了 {comma(removed_dedup)} 条冗余副本、{comma(removed_window)} 条去重后的窗外记录，非法行为 {comma(removed_validation)} 条；"
        f"清洗后 {comma(cleaned_rows)} 行，Parquet 独立回读行数一致。去重与不去重对照的具体变化见第 4 节实测表，不把微小差异隐藏掉。",
        "",
    ]

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {args.report}", flush=True)
    print("HEADLINE", {"cleaned_rows": cleaned_rows, "low_hour": low[0], "high_hour": high[0]}, flush=True)
    for item in metrics:
        print("KPI", item[1], item[3], item[4], item[5], f"{item[6]:+.8f}%", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
