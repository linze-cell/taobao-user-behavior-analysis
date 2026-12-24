"""Run Stage 5 time-pattern SQL, save result tables, and write reports/05_time.md."""

from __future__ import annotations

import argparse
import csv
from collections import OrderedDict
from pathlib import Path

import duckdb

from profile_data import comma, markdown_table, pct, text
from sql_runner import load_named_queries, run_query


ROOT = Path(__file__).resolve().parents[1]
WEEKDAY_CN = {"Monday": "周一", "Tuesday": "周二", "Wednesday": "周三", "Thursday": "周四", "Friday": "周五", "Saturday": "周六", "Sunday": "周日"}
BEHAVIORS = ["pv", "fav", "cart", "buy"]
BEHAVIOR_CN = {"pv": "浏览 pv", "fav": "收藏 fav", "cart": "加购 cart", "buy": "购买 buy"}


def two(value) -> str:
    return f"{float(value):,.2f}"


def rows_as_dicts(results, name: str) -> list[dict]:
    columns, rows = results[name]
    return [dict(zip(columns, row)) for row in rows]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "clean" / "ub.duckdb")
    parser.add_argument("--sql", type=Path, default=ROOT / "sql" / "05_time.sql")
    parser.add_argument("--report", type=Path, default=ROOT / "reports" / "05_time.md")
    parser.add_argument("--tables", type=Path, default=ROOT / "reports" / "tables")
    args = parser.parse_args()
    if not args.db.exists():
        raise FileNotFoundError(f"{args.db} not found. Run src/build_db.py first.")

    conn = duckdb.connect(str(args.db))
    conn.execute("SET threads=8")
    conn.execute("SET memory_limit='6GB'")
    results: OrderedDict[str, tuple[list[str], list[tuple]]] = OrderedDict()
    for name, sql in load_named_queries(args.sql).items():
        columns, rows = run_query(conn, sql)
        results[name] = (columns, rows)
        args.tables.mkdir(parents=True, exist_ok=True)
        with (args.tables / f"05_{name}.csv").open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            writer.writerows(rows)
        print(f"{name}: {len(rows)} row(s)", flush=True)
    conn.close()

    hourly = rows_as_dicts(results, "hourly_behavior_distribution")
    hourly_total = rows_as_dicts(results, "hourly_totals")
    wd_behavior = rows_as_dicts(results, "weekday_behavior_distribution")
    wd_total = rows_as_dicts(results, "weekday_totals")
    ww_overall = rows_as_dicts(results, "weekend_weekday_overall")
    ww_behavior = rows_as_dicts(results, "weekend_weekday_by_behavior")
    weekend_instances = rows_as_dicts(results, "weekend_instances_overall")

    # Shape, totals and reconciliation.
    assert len(hourly) == 96 and len(hourly_total) == 24
    assert [int(row["event_hour_beijing"]) for row in hourly_total] == list(range(24))
    by_hour_behavior = {(int(row["event_hour_beijing"]), row["behavior_type"]): row for row in hourly}
    assert set(by_hour_behavior) == {(hour, behavior) for hour in range(24) for behavior in BEHAVIORS}
    total_events = sum(int(row["event_count"]) for row in hourly_total)
    assert total_events == 100095182
    assert sum(int(row["total_events"]) for row in wd_total) == total_events
    assert sum(int(row["total_events"]) for row in ww_overall) == total_events
    assert sum(int(row["total_events"]) for row in weekend_instances) == next(int(row["total_events"]) for row in ww_overall if row["day_type"] == "weekend_sat_sun")
    behavior_totals = {}
    for behavior in BEHAVIORS:
        values = [row for row in hourly if row["behavior_type"] == behavior]
        assert len(values) == 24 and [int(row["event_hour_beijing"]) for row in values] == list(range(24))
        behavior_totals[behavior] = sum(int(row["event_count"]) for row in values)
        assert all(abs(float(row["avg_events_per_day"]) - int(row["event_count"]) / 9.0) < 0.011 for row in values)
        wd_values = [row for row in wd_behavior if row["behavior_type"] == behavior]
        assert len(wd_values) == 7 and sum(int(row["total_events"]) for row in wd_values) == behavior_totals[behavior]
        ww = next(row for row in ww_behavior if row["behavior_type"] == behavior)
        assert int(ww["weekday_events"]) + int(ww["weekend_events"]) == behavior_totals[behavior]
        assert int(ww["weekday_calendar_days"]) == 5 and int(ww["weekend_calendar_days"]) == 4
    assert behavior_totals == {"pv": 89660671, "fav": 2888258, "cart": 5530446, "buy": 2015807}
    assert len(wd_total) == 7 and [row["weekday_name"] for row in wd_total] == ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    assert [int(row["calendar_days"]) for row in wd_total] == [1, 1, 1, 1, 1, 2, 2]
    assert sum(int(row["calendar_days"]) for row in wd_total) == 9
    assert all(abs(float(row["avg_events_per_calendar_day"]) - int(row["total_events"]) / int(row["calendar_days"])) < 0.011 for row in wd_total)
    assert len(wd_behavior) == 28
    for row in wd_behavior:
        assert abs(float(row["avg_events_per_calendar_day"]) - int(row["total_events"]) / int(row["calendar_days"])) < 0.011

    overall_by_day_type = {row["day_type"]: row for row in ww_overall}
    weekday = overall_by_day_type["weekday_mon_fri"]
    weekend = overall_by_day_type["weekend_sat_sun"]
    weekday_avg = float(weekday["avg_events_per_calendar_day"])
    weekend_avg = float(weekend["avg_events_per_calendar_day"])
    weekend_lift = (weekend_avg - weekday_avg) / weekday_avg * 100.0
    first_weekend = next(row for row in weekend_instances if row["weekend_instance"] == "first_weekend")
    last_weekend = next(row for row in weekend_instances if row["weekend_instance"] == "last_weekend")
    first_lift = (float(first_weekend["avg_events_per_day"]) - weekday_avg) / weekday_avg * 100.0
    last_lift = (float(last_weekend["avg_events_per_day"]) - weekday_avg) / weekday_avg * 100.0
    assert abs((int(weekend["total_events"]) / int(weekend["calendar_days"])) - weekend_avg) < 0.04
    assert int(weekend["calendar_days"]) == 4 and int(weekday["calendar_days"]) == 5

    peak = max(hourly_total, key=lambda row: int(row["event_count"]))
    trough = min(hourly_total, key=lambda row: int(row["event_count"]))
    peak_count, trough_count = int(peak["event_count"]), int(trough["event_count"])
    peak_to_trough = peak_count / trough_count
    highest_three = sorted(hourly_total, key=lambda row: int(row["event_count"]), reverse=True)[:3]
    lowest_three = sorted(hourly_total, key=lambda row: int(row["event_count"]))[:3]
    evening_share = 100.0 * sum(int(row["event_count"]) for row in hourly_total if int(row["event_hour_beijing"]) in (20, 21, 22)) / total_events
    trough_share = 100.0 * sum(int(row["event_count"]) for row in hourly_total if int(row["event_hour_beijing"]) in (3, 4, 5)) / total_events
    behavior_peaks = {}
    for behavior in BEHAVIORS:
        vals = [row for row in hourly if row["behavior_type"] == behavior]
        behavior_peaks[behavior] = {
            "peak": max(vals, key=lambda row: int(row["event_count"])),
            "trough": min(vals, key=lambda row: int(row["event_count"])),
        }

    lines: list[str] = []
    lines += ["# 05 · 时间习惯：24 小时节律与星期效应", ""]
    lines += [
        "> 对象：清洗后的 `ub`，100,095,182 条合法行为；时间字段为显式北京时间 `dt`，覆盖 2017-11-25～2017-12-03 共 **9 个完整自然日**。",
        "> SQL：`sql/05_time.sql`；原始结果在 `reports/tables/05_*.csv`。运行 `python src/make_figures.py` 生成 [小时图](../figures/05_hourly_pattern.png) 与 [星期图](../figures/06_weekday_pattern.png)，运行 `python src/time_report.py` 重跑本报告。",
        "",
        "## 口径",
        "",
        "- **24 小时 × 行为**：小时从北京时间 `dt` 取整点小时段（如 21 时表示 21:00:00–21:59:59）。每个“小时 × 行为”的总次数直接计数；**按天平均 = 9 天该小时该行为总次数 ÷ 9**。",
        "- **星期分布**：窗口内周一至周五各实际出现 1 次，周六、周日各出现 2 次（共 9 天）。**星期几日均 = 该星期几的期内全部次数 ÷ 该星期几实际出现的日历天数**，不是把各星期几的数值直接横比合计。",
        "- **周末**定义为周六、周日（4 个日历日），工作日定义为周一至周五（5 个日历日）；本数据窗口无额外法定节假日调整。",
        "- 所有“高峰/低谷/周末更高”都是本观察窗口的描述；星期与日期、促销时点、双 12 临近等混在一起，不能当因果。",
        "",
        "## 结论摘要",
        "",
        f"- **全天高峰在 21 时**：{comma(peak_count)} 条，日均 **{two(peak['avg_events_per_day'])} 条**，占全部合法事件 **{pct(peak['pct_of_all_events'])}**；22 时 {comma(highest_three[1]['event_count'])} 条紧随其后。**低谷在 04 时**：{comma(trough_count)} 条，日均 **{two(trough['avg_events_per_day'])} 条**，只占 {pct(trough['pct_of_all_events'])}；峰值小时事件量约为低谷的 **{peak_to_trough:.2f} 倍**。",
        f"- **晚间 20–22 时三个小时贡献全天 {evening_share:.2f}% 的事件**（3/24 的时间）；凌晨 03–05 时三个小时合计仅 {trough_share:.2f}%。分行为看，`pv`、`buy` 的单小时峰值在 21 时，`fav`、`cart` 在 22 时；四类行为的最低小时都在 04 时。",
        f"- **把周六、周日各 2 天按日历日平均后，周末日均 {comma(round(weekend_avg))} 条，较工作日 {comma(round(weekday_avg))} 条高 {weekend_lift:+.2f}%**。但周末效应在本数据中不稳定：首个周末（11-25～26）日均较工作日仅 {first_lift:+.2f}%，末个周末（12-02～03）却是 {last_lift:+.2f}%；整体周末溢价主要来自临近 12 月的那个周末。",
        f"- **分行为的周末日均增幅不同**：`pv` {float(next(row for row in ww_behavior if row['behavior_type']=='pv')['weekend_lift_pct']):+.2f}%、`fav` {float(next(row for row in ww_behavior if row['behavior_type']=='fav')['weekend_lift_pct']):+.2f}%、`cart` {float(next(row for row in ww_behavior if row['behavior_type']=='cart')['weekend_lift_pct']):+.2f}%、`buy` 仅 {float(next(row for row in ww_behavior if row['behavior_type']=='buy')['weekend_lift_pct']):+.2f}%。周末的浏览、收藏、加购抬升明显大于购买事件，值得做体验优化假设，但不能据此断言周末导致购买意愿低。",
        "",
        "## 1 · 24 小时 × 行为：总次数",
        "",
        "每格是该行为在过去 9 天该小时段的总条数；右侧另有四类合计。完整长表（含占比、日均）见 `reports/tables/05_hourly_behavior_distribution.csv`。",
        "",
    ]
    total_rows = []
    for hour_row in hourly_total:
        hour = int(hour_row["event_hour_beijing"])
        cells = [f"{hour:02d}:00–{hour:02d}:59"]
        for behavior in BEHAVIORS:
            cells.append(comma(by_hour_behavior[(hour, behavior)]["event_count"]))
        cells.append(comma(hour_row["event_count"]))
        total_rows.append(cells)
    total_rows.append(["合计", *[comma(behavior_totals[b]) for b in BEHAVIORS], comma(total_events)])
    lines += markdown_table(["小时段", "pv", "fav", "cart", "buy", "四类合计"], total_rows, right={1, 2, 3, 4, 5})
    lines += ["", "### 按天平均（每个小时段的 9 日平均条数）", "", "口径：上表对应单元格 ÷ 9 个日历日，保留两位小数；不是“有行为的天数”平均。", ""]
    avg_rows = []
    for hour_row in hourly_total:
        hour = int(hour_row["event_hour_beijing"])
        cells = [f"{hour:02d} 时"]
        for behavior in BEHAVIORS:
            cells.append(two(by_hour_behavior[(hour, behavior)]["avg_events_per_day"]))
        cells.append(two(hour_row["avg_events_per_day"]))
        avg_rows.append(cells)
    lines += markdown_table(["小时", "pv 日均", "fav 日均", "cart 日均", "buy 日均", "四类合计日均"], avg_rows, right={1, 2, 3, 4, 5})
    lines += [
        "",
        "![24小时行为节律](../figures/05_hourly_pattern.png)",
        "",
        "*图 05 · A 为四类行为合计的总事件数（橙色柱突出峰值、青色柱突出低谷）；B 为各行为按自身全期总量归一化后的小时占比，用于比较形状，四条线的绝对量级不同。日均=总数÷9。*",
        "",
        "分行为峰谷（每小时总次数，不是日均）：",
        "",
    ]
    peak_rows = []
    for behavior in BEHAVIORS:
        p = behavior_peaks[behavior]["peak"]
        t = behavior_peaks[behavior]["trough"]
        peak_rows.append([BEHAVIOR_CN[behavior], f"{int(p['event_hour_beijing']):02d} 时", comma(p["event_count"]), f"{int(t['event_hour_beijing']):02d} 时", comma(t["event_count"])])
    lines += markdown_table(["行为", "峰值小时", "峰值小时次数", "低谷小时", "低谷小时次数"], peak_rows, right={2, 4})
    lines += ["", "注意：分行为曲线是各自归一化，不能拿 `pv` 的小时占比与 `buy` 的小时占比直接比较绝对量；只能比较峰谷位置与形状。", ""]

    lines += ["## 2 · 星期分布：用全部 9 天并按实际出现天数取平均", ""]
    lines += [
        "例如周六在数据中有 2017-11-25 与 2017-12-02 两天，因此周六日均 = 两天周六合计 ÷ 2，而不是直接拿两天合计与只出现 1 天的周一比。原清单提到原项目只用 11-27～12-03 七天并直接相加；本报告用全 9 天并按实际出现日历天数归一化，避免周末被重复天数抬高或按日直接相加的偏差。",
        "",
    ]
    wd_table = []
    for row in wd_total:
        wd_table.append([
            WEEKDAY_CN[row["weekday_name"]], str(row["calendar_days"]), comma(row["total_events"]),
            two(row["avg_events_per_calendar_day"]), pct(row["pct_of_total_events"]),
        ])
    lines += markdown_table(["星期", "期内出现天数", "期内总事件数", "日均事件数（÷出现天数）", "占 9 日总事件"], wd_table, right={1, 2, 3, 4})
    lines += ["", "注：最后一列“占 9 日总事件”是合计口径，不是日均；周六、周日各占约四分之一合计是因为各出现 2 天。比较星期差异请看“日均事件数”列。", ""]
    lines += ["### 各行为的星期日均（条/每个该星期几的日历日）", ""]
    wd_avg_rows = []
    for index, weekday_row in enumerate(wd_total):
        name = weekday_row["weekday_name"]
        cells = [WEEKDAY_CN[name], str(weekday_row["calendar_days"])]
        for behavior in BEHAVIORS:
            found = next(row for row in wd_behavior if row["weekday_name"] == name and row["behavior_type"] == behavior)
            cells.append(two(found["avg_events_per_calendar_day"]))
        wd_avg_rows.append(cells)
    lines += markdown_table(["星期", "出现天数", "pv 日均", "fav 日均", "cart 日均", "buy 日均"], wd_avg_rows, right={1, 2, 3, 4, 5})
    lines += [
        "",
        "![星期与周末节律](../figures/06_weekday_pattern.png)",
        "",
        "*图 06 · A 为各星期几的日均事件总数（柱下标注期内出现天数）；B 为该行为周末日均相对工作日日均的百分比增幅。周末样本只有 4 个日历日、且内部差异大，见下节。*",
        "",
        "## 3 · 周末效应：按日均比较，并检查两个周末是否一致",
        "",
    ]
    lines += markdown_table(
        ["日期类型", "日历天数", "期内总事件数", "日均事件数"],
        [
            ["工作日（周一至周五）", comma(weekday["calendar_days"]), comma(weekday["total_events"]), two(weekday_avg)],
            ["周末（周六、周日）", comma(weekend["calendar_days"]), comma(weekend["total_events"]), two(weekend_avg)],
        ],
        right={1, 2, 3},
    )
    lines += [
        "",
        f"周末日均较工作日 **{weekend_lift:+.2f}%**（多 {two(weekend_avg - weekday_avg)} 条/日）。这只是一个汇总差异，下面拆开两个周末：",
        "",
    ]
    wk_inst_rows = []
    for row in weekend_instances:
        avg = float(row["avg_events_per_day"])
        lift = (avg - weekday_avg) / weekday_avg * 100.0
        label = "首个周末" if row["weekend_instance"] == "first_weekend" else "末个周末"
        wk_inst_rows.append([label, f"{text(row['start_date'])}～{text(row['end_date'])}", comma(row["total_events"]), two(avg), f"{lift:+.2f}%"])
    lines += markdown_table(["周末实例", "日期", "两日合计事件", "日均事件数", "相对工作日日均"], wk_inst_rows, right={2, 3, 4})
    lines += ["", "分行为的周末/工作日日均对比：", ""]
    ww_table = []
    for behavior in BEHAVIORS:
        row = next(row for row in ww_behavior if row["behavior_type"] == behavior)
        ww_table.append([
            BEHAVIOR_CN[behavior], two(row["weekday_avg_events_per_day"]), two(row["weekend_avg_events_per_day"]),
            f"{float(row['weekend_lift_pct']):+.2f}%",
        ])
    lines += markdown_table(["行为", "工作日日均（5 天）", "周末日均（4 天）", "周末相对工作日"], ww_table, right={1, 2, 3})
    lines += [
        "",
        f"**关键限定**：汇总的周末日均较工作日高 {weekend_lift:+.2f}%，但首个周末仅高 {first_lift:+.2f}%、末个周末高 {last_lift:+.2f}%。这说明“周末更高”并不是本窗口内稳定的两天规律；末周末同时临近双 12，周末、临近促销窗口与时间趋势无法拆分。因此不能把 +{weekend_lift:.2f}% 全部归因于星期几。",
        "",
        "## 4 · 业务解释（每项一句）",
        "",
        f"- **高峰时段（20–22 时，21 时最高）**：晚间 20–22 时只占一天的八分之一时间却承载 {evening_share:.2f}% 的行为，可能是下班后休闲浏览与下单集中时段，适合优先保障 App 稳定性、在线客服与晚间营销触达的容量，并用小流量实验验证提效。",
        "- **低谷时段（03–05 时，04 时最低）**：凌晨 3–5 时合计仅约 "
        f"{trough_share:.2f}% 的行为，用户活跃稀少，适合安排非实时的数据批处理、系统维护与次日素材准备，不宜把成本高昂的重点触达集中于此。",
        f"- **周末效应（周末日均较工作日 {weekend_lift:+.2f}%，但仅末周末明显）**：周末浏览、收藏、加购的日均增幅约 17%–20% 而购买仅 +{float(next(row for row in ww_behavior if row['behavior_type']=='buy')['weekend_lift_pct']):.2f}%，可能是闲暇增加带来更多浏览与备购动作，但主要由 12-02～03 拉动，业务上应把“周末加大收藏加购引导”当待验证假设，并用更长多周数据或对照实验确认。",
        "",
        "## 5 · 复现",
        "",
        "```powershell",
        r".\.venv\Scripts\python.exe src\make_figures.py  # 生成 figures\05_hourly_pattern.png 与 06_weekday_pattern.png",
        r".\.venv\Scripts\python.exe src\time_report.py    # 重跑阶段 5 查询、结果表与本报告",
        "```",
        "",
    ]

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {args.report}", flush=True)
    print("HEADLINE", {
        "peak_hour": peak["event_hour_beijing"], "trough_hour": trough["event_hour_beijing"],
        "weekend_lift_pct": round(weekend_lift, 2), "first_weekend_lift_pct": round(first_lift, 2),
        "last_weekend_lift_pct": round(last_lift, 2),
    }, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
