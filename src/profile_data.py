"""Run the named Stage 1 profile queries, save result tables, and write the report."""

from __future__ import annotations

import argparse
import csv
from collections import OrderedDict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb

from sql_runner import load_named_queries, run_query


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_ROWS = 100_150_807
WEEKDAY_CN = {
    "Monday": "周一", "Tuesday": "周二", "Wednesday": "周三", "Thursday": "周四",
    "Friday": "周五", "Saturday": "周六", "Sunday": "周日",
}


def comma(value) -> str:
    return f"{int(value):,}"


def pct(value) -> str:
    return f"{float(value):.4f}%"


def text(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (datetime, date)):
        return value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return str(value)


def markdown_table(headers: list[str], rows: list[list], right: set[int] | None = None) -> list[str]:
    right = right or set()
    lines = ["| " + " | ".join(headers) + " |"]
    lines.append("| " + " | ".join("---:" if i in right else "---" for i in range(len(headers))) + " |")
    for row in rows:
        lines.append("| " + " | ".join(text(cell).replace("|", "\\|") for cell in row) + " |")
    return lines


def first(results, name: str) -> dict:
    columns, rows = results[name]
    return dict(zip(columns, rows[0]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "clean" / "ub.duckdb")
    parser.add_argument("--sql", type=Path, default=ROOT / "sql" / "01_load_and_profile.sql")
    parser.add_argument("--report", type=Path, default=ROOT / "reports" / "01_data_profile.md")
    parser.add_argument("--tables", type=Path, default=ROOT / "reports" / "tables")
    args = parser.parse_args()
    if not args.db.exists():
        raise FileNotFoundError(f"DuckDB database not found: {args.db}. Run src/build_db.py first.")

    queries = load_named_queries(args.sql)
    conn = duckdb.connect(str(args.db))
    conn.execute("SET threads=8")
    conn.execute("SET memory_limit='6GB'")
    temp_dir = args.db.parent / "tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    conn.execute(f"SET temp_directory='{temp_dir.as_posix()}'")
    results: OrderedDict[str, tuple[list[str], list[tuple]]] = OrderedDict()
    for name, sql in queries.items():
        if name == "load_raw":
            continue
        columns, rows = run_query(conn, sql)
        results[name] = (columns, rows)
        if not name.startswith("_"):
            args.tables.mkdir(parents=True, exist_ok=True)
            with (args.tables / f"01_{name}.csv").open("w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                writer.writerow(columns)
                writer.writerows(rows)
        print(f"{name}: {len(rows)} row(s)", flush=True)
    conn.close()

    summary = first(results, "dataset_summary")
    nulls = first(results, "null_counts")
    unexpected = int(results["unexpected_behavior_count"][1][0][0])
    duplicate = first(results, "duplicate_summary")
    duplicate_users = int(results["duplicate_users"][1][0][0])
    window = first(results, "window_counts_raw")
    window_bounds = first(results, "window_time_bounds_raw")
    cleaning = first(results, "cleaning_counts")
    daily_rows = results["daily_event_counts"][1]
    window_daily_rows = results["window_daily_counts"][1]
    outside_daily_rows = [
        row for row in daily_rows
        if not date(2017, 11, 25) <= row[0] <= date(2017, 12, 3)
    ]

    raw_rows = int(cleaning["raw_rows"])
    after_dedup = int(cleaning["after_full_row_dedup_rows"])
    after_window = int(cleaning["after_dedup_and_window_rows"])
    final_rows = int(cleaning["final_rows_after_all_filters"])
    invalid_in_window = int(cleaning["invalid_behavior_rows_in_window"])
    if raw_rows != after_dedup + int(cleaning["rows_removed_by_dedup"]):
        raise AssertionError("Deduplication count reconciliation failed")
    if after_dedup != after_window + int(cleaning["rows_removed_by_dedup_and_window"]):
        raise AssertionError("Window count reconciliation failed")
    if after_window != final_rows + invalid_in_window:
        raise AssertionError("Behavior validation count reconciliation failed")
    if int(summary["total_rows"]) != raw_rows:
        raise AssertionError("Summary row count differs from cleaning counts")

    lines: list[str] = []
    lines += ["# 01 · 原始数据画像", ""]
    lines += [
        "> 对象：`ub_raw`（UserBehavior.csv 原样五列，仅按声明类型读入）。",
        "> 生成方式：`python src/profile_data.py`；SQL 见 `sql/01_load_and_profile.sql`，"
        "每条查询的原始结果保存在 `reports/tables/01_*.csv`。除特别注明外，百分比以原始总行为分母。",
        "",
        "## 结论摘要",
        "",
    ]
    if raw_rows == EXPECTED_ROWS:
        lines.append(f"- **规模对账通过**：原始 {comma(raw_rows)} 行、{int(summary['column_count'])} 列，与清单预期 {comma(EXPECTED_ROWS)} 行一致。")
    else:
        lines.append(f"- **规模与清单预期不一致**：实际 {comma(raw_rows)} 行，预期 {comma(EXPECTED_ROWS)} 行，差 {raw_rows - EXPECTED_ROWS:+,} 行；需先查明，不修改数字凑数。")
    lines.append(f"- **行为值**：共 {len(results['behavior_counts'][1])} 种取值；不在 `pv/fav/cart/buy` 的记录 {comma(unexpected)} 条。")
    lines.append(f"- **原始时间戳质量预警**：原样换算北京时间后为 `{text(summary['min_ts_beijing'])}` 至 `{text(summary['max_ts_beijing'])}`，出现 {len(daily_rows)} 个不同日期；不能把原始极值当成 9 天业务观察期。")
    lines.append(f"- **目标业务窗口**：北京时间 2017-11-25 至 2017-12-03 内共 {len(window_daily_rows)} 个日期、{comma(window['inside_window_rows'])} 行；窗外 {comma(window['outside_window_rows'])} 行必须先过滤。")
    lines.append(f"- **完全重复行**：多余副本 {comma(duplicate['redundant_rows'])} 行，涉及重复组 {comma(duplicate['duplicate_groups'])} 组；按“组内任一副本所属用户”去重计数，涉及 {comma(duplicate_users)} 名用户。")
    lines.append(f"- **时间窗外**：原始数据中 {comma(window['outside_window_rows'])} 行（早于窗口 {comma(window['before_window_rows'])} 行、不早于上界 {comma(window['after_window_rows'])} 行）。")
    lines.append(f"- **清洗后的候选分析集**：全列去重、窗口过滤、行为值校验后 {comma(final_rows)} 行；较原始少 {comma(raw_rows - final_rows)} 行。清洗规则与 KPI 影响在阶段 2 展开。")
    lines += ["", "## 1 · 表结构与原始体量", ""]
    lines += markdown_table(
        ["列名", "DuckDB 类型", "允许 NULL"],
        [[r[0], r[1], r[2]] for r in results["schema"][1]],
    )
    lines += [
        "",
        "CSV 无表头。五列依次为用户、商品、类目、行为类型、Unix 秒时间戳；"
        "`user_id`、`item_id`、`category_id`、`ts` 为 `BIGINT`，`behavior_type` 为 `VARCHAR`。",
        "",
        "| 指标 | 实测值 |",
        "| --- | ---: |",
        f"| 行数 | {comma(summary['total_rows'])} |",
        f"| 列数 | {int(summary['column_count'])} |",
        f"| `min(ts)` | {comma(summary['min_ts'])} |",
        f"| `max(ts)` | {comma(summary['max_ts'])} |",
        f"| 最小时间戳 → 北京时间 | {text(summary['min_ts_beijing'])} |",
        f"| 最大时间戳 → 北京时间 | {text(summary['max_ts_beijing'])} |",
        "",
        "时间换算使用 `timezone('Asia/Shanghai', to_timestamp(ts))`。这一步只做显式时区转换，不假定服务器会话时区。",
        "",
        f"**与清单描述的差异**：清单概括业务观察期为 9 天；但未经清洗的原始 `ts` 极值换算后跨越 {summary['min_ts_beijing'].year}–{summary['max_ts_beijing'].year} 年，共出现 {len(daily_rows)} 个日期。"
        f"目标窗口内的原始极值为 `{text(window_bounds['min_dt_beijing_in_window'])}` 至 `{text(window_bounds['max_dt_beijing_in_window'])}`，"
        f"对应 `ts` 从 {comma(window_bounds['min_ts_in_window'])} 到 {comma(window_bounds['max_ts_in_window'])}，窗口内 {comma(window_bounds['raw_rows_in_window'])} 行。"
        "这里的差异本身是数据质量发现，因此保留原始观测并显式过滤，而不是修改原始时间戳。",
        "",
        "## 2 · 空值与行为类型分布",
        "",
    ]
    lines += markdown_table(
        ["列", "空值数"],
        [[name, comma(nulls[f"{name}_nulls"])] for name in ["user_id", "item_id", "category_id", "behavior_type", "ts"]],
        right={1},
    )
    total_nulls = sum(int(nulls[f"{name}_nulls"]) for name in ["user_id", "item_id", "category_id", "behavior_type", "ts"])
    lines += ["", f"五列合计空值单元格 **{comma(total_nulls)}** 个。", ""]
    lines += markdown_table(
        ["behavior_type", "事件数", "占原始总行数"],
        [[r[0] if r[0] is not None else "NULL", comma(r[1]), pct(r[2])] for r in results["behavior_counts"][1]],
        right={1, 2},
    )
    lines += ["", "行为分布按出现次数排序；如出现非预期取值，保留在表中以便追查，不先验删除。", "", "## 3 · 日期分布（北京时间）", ""]
    lines += [
        f"原始 `ts` 按北京时间聚合得到 {len(daily_rows)} 个日期，其中目标窗口内 {len(window_daily_rows)} 个、目标窗外 {len(outside_daily_rows)} 个。"
        f"下表列出目标窗口内的 {len(window_daily_rows)} 天（按原始表、未去重计数）；全部日期的分布保存在 `reports/tables/01_daily_event_counts.csv`。",
        "",
    ]
    lines += markdown_table(
        ["日期", "星期", "行为条数", "占原始总行数"],
        [[text(r[0]), WEEKDAY_CN.get(r[1], text(r[1])), comma(r[2]), pct(r[3])] for r in window_daily_rows],
        right={2, 3},
    )
    window_daily_sum = sum(int(r[2]) for r in window_daily_rows)
    all_daily_sum = sum(int(r[2]) for r in daily_rows)
    lines += [
        "",
        f"目标 9 天加总 **{comma(window_daily_sum)}** 行，与 `window_counts_raw.inside_window_rows` 的差为 **{window_daily_sum - int(window['inside_window_rows']):+,}**；"
        f"全部 {len(daily_rows)} 个日期加总 **{comma(all_daily_sum)}** 行，与原始总行数的差为 **{all_daily_sum - raw_rows:+,}**。",
        "",
        "**窗外的异常日期（按行为条数降序前 8 个，仅用于诊断，不进入分析口径）**：",
        "",
    ]
    unexpected_dates = sorted(outside_daily_rows, key=lambda r: int(r[2]), reverse=True)[:8]
    lines += markdown_table(
        ["日期", "行为条数"],
        [[text(r[0]), comma(r[2])] for r in unexpected_dates],
        right={1},
    )
    lines += [
        "",
        f"窗外日期合计 {comma(window['outside_window_rows'])} 行。边界附近和远古/未来时间戳混入说明仅靠“看起来像 9 天”的描述不可靠，需要显式窗口规则；阶段 2 将删除这些记录并核对 KPI 影响。",
        "",
    ]
    lines += ["## 4 · 完全重复行", ""]
    lines += [
        "口径：五列 `user_id, item_id, category_id, behavior_type, ts` 完全相等视为同一行；"
        "若某组有 `k` 条，则重复组数计 1、冗余副本计 `k-1`、组内行数计 `k`。",
        "“涉及用户数”指至少有一条记录落在重复组内的去重用户数，不是仅计多余副本的用户数。",
        "",
    ]
    lines += markdown_table(
        ["重复组数", "组内总行数", "冗余副本（可删计数）", "涉及用户数"],
        [[comma(duplicate["duplicate_groups"]), comma(duplicate["rows_in_duplicate_groups"]), comma(duplicate["redundant_rows"]), comma(duplicate_users)]],
        right={0, 1, 2, 3},
    )
    by_behavior = results["duplicate_by_behavior"][1]
    lines += [""]
    if by_behavior:
        lines += markdown_table(
            ["行为", "重复组数", "冗余副本", "组内行数", "涉及用户数"],
            [[r[0], comma(r[1]), comma(r[2]), comma(r[3]), comma(r[4])] for r in by_behavior],
            right={1, 2, 3, 4},
        )
    else:
        lines.append("未发现完全重复行。")
    lines += ["", "**判断的边界**：五列相同只能证明记录内容相同，无法仅凭数据区分“重复日志”与“同一用户同一秒对同一商品做同一动作”。本阶段只记录证据；阶段 2 的主口径沿用去重，并给出不去重敏感性对照。", ""]
    if results["duplicate_examples"][1]:
        lines += ["重复次数最多的 10 组（按原始字段展示）：", ""]
        lines += markdown_table(
            ["user_id", "item_id", "category_id", "behavior_type", "ts", "copies"],
            [list(r) for r in results["duplicate_examples"][1]],
            right={5},
        )
        lines += [""]
    lines += ["## 5 · 时间窗边界", ""]
    lines += [
        "窗口按北京时间左闭右开：`2017-11-25 00:00:00 ≤ dt < 2017-12-04 00:00:00`。"
        "下表的计数对象是原始表（含重复与潜在异常行为）。",
        "",
    ]
    lines += markdown_table(
        ["区间", "原始行数"],
        [
            ["早于 2017-11-25 00:00:00", comma(window["before_window_rows"])],
            ["晚于或等于 2017-12-04 00:00:00", comma(window["after_window_rows"])],
            ["窗口内", comma(window["inside_window_rows"])],
            ["**窗口外合计**", f"**{comma(window['outside_window_rows'])}**"],
        ],
        right={1},
    )
    lines += ["", f"窗口内 + 窗口外 = {comma(int(window['inside_window_rows']) + int(window['outside_window_rows']))}，与原始总行数 {comma(raw_rows)} 对账差 {int(window['inside_window_rows']) + int(window['outside_window_rows']) - raw_rows:+,}。", ""]
    lines += ["## 6 · 去重、窗过滤与行为校验的行数桥", ""]
    lines += markdown_table(
        ["步骤", "剩余行数", "累计减少"],
        [
            ["原始读入", comma(raw_rows), "0"],
            ["全五列 `DISTINCT` 后", comma(after_dedup), comma(int(cleaning["rows_removed_by_dedup"]))],
            ["再去掉北京时间窗外记录后", comma(after_window), comma(raw_rows - after_window)],
            ["再保留四类合法行为后（候选分析集）", comma(final_rows), comma(raw_rows - final_rows)],
        ],
        right={1, 2},
    )
    lines += [
        "",
        f"- 去重冗余：{comma(int(cleaning['rows_removed_by_dedup']))}；去重后窗口外：{comma(int(cleaning['rows_removed_by_dedup_and_window']))}；"
        f"窗口内非法/空行为值：{comma(invalid_in_window)}。",
        f"- 三条行数等式均通过断言：原始 = 去重后 + 去重删减；去重后 = 窗内 + 窗外；窗内 = 合法行为候选集 + 非法行为。",
        f"- 与清单预期行数 {comma(EXPECTED_ROWS)}：{'一致' if raw_rows == EXPECTED_ROWS else '不一致，见摘要警告'}。",
        "",
        "## 7 · 复现",
        "",
        "```powershell",
        r".\.venv\Scripts\python.exe src\build_db.py      # 重读原始 CSV，建立 ub_raw",
        r".\.venv\Scripts\python.exe src\profile_data.py  # 运行画像 SQL，生成结果表与本报告",
        "```",
        "",
        "约束：本报告只描述实际读到的数据和口径定义；阶段 2 才把清洗落成 parquet 并比较 KPI 敏感性。",
        "",
    ]
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {args.report}", flush=True)
    print("HEADLINE", {"rows": raw_rows, "after_dedup": after_dedup, "after_window": after_window, "final": final_rows}, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
