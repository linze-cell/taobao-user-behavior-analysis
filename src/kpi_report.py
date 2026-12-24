"""Run Stage 3 SQL, save auditable result tables, and write reports/03_kpi.md."""

from __future__ import annotations

import argparse
import csv
from collections import OrderedDict
from pathlib import Path

import duckdb

from profile_data import comma, markdown_table, pct, text
from sql_runner import load_named_queries, run_query


ROOT = Path(__file__).resolve().parents[1]
WEEKDAY_CN = {
    "Monday": "周一", "Tuesday": "周二", "Wednesday": "周三", "Thursday": "周四",
    "Friday": "周五", "Saturday": "周六", "Sunday": "周日",
}


def rows_as_dicts(results, name: str) -> list[dict]:
    columns, rows = results[name]
    return [dict(zip(columns, row)) for row in rows]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "clean" / "ub.duckdb")
    parser.add_argument("--sql", type=Path, default=ROOT / "sql" / "03_kpi.sql")
    parser.add_argument("--report", type=Path, default=ROOT / "reports" / "03_kpi.md")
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
        with (args.tables / f"03_{name}.csv").open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            writer.writerows(rows)
        print(f"{name}: {len(rows)} row(s)", flush=True)
    conn.close()

    overall = rows_as_dicts(results, "total_kpis")[0]
    behaviors = rows_as_dicts(results, "behavior_structure")
    daily = rows_as_dicts(results, "daily_kpis")
    recon = rows_as_dicts(results, "daily_total_reconciliation")[0]
    first_last = rows_as_dicts(results, "first_last_day_change")[0]
    growth = rows_as_dicts(results, "daily_growth")
    weekend = rows_as_dicts(results, "weekend_pair_compare")[0]

    assert len(daily) == 9 and [row["activity_date"] for row in daily] == sorted(row["activity_date"] for row in daily)
    assert int(recon["date_count"]) == 9
    behavior_counts = {row["behavior_type"]: int(row["event_count"]) for row in behaviors}
    overall_event_counts = {
        "pv": int(overall["pv_events"]),
        "fav": behavior_counts["fav"],
        "cart": behavior_counts["cart"],
        "buy": int(overall["buy_events"]),
    }
    for key in ("pv", "fav", "cart", "buy"):
        assert int(recon[f"{key}_from_daily"]) == int(recon[f"{key}_overall"]) == overall_event_counts[key]
    assert sum(int(row["event_count"]) for row in behaviors) == int(overall["total_events"]) == 100095182
    assert int(overall["uv_all_active"]) - int(overall["uv_pv"]) == int(overall["all_active_but_no_pv_users"])
    assert int(overall["uv_pv"]) <= sum(int(row["uv_pv"]) for row in daily)
    assert int(overall["buyer_users"]) <= sum(int(row["buyer_users"]) for row in daily)
    assert sum(int(row["pv_events"]) for row in daily) == int(overall["pv_events"])
    assert sum(int(row["buy_events"]) for row in daily) == int(overall["buy_events"])
    assert [row["activity_date"] for row in daily] == [row["activity_date"] for row in growth]
    assert growth[0]["pv_dod_pct"] is None and growth[0]["buy_dod_pct"] is None

    peak_pv = max(daily, key=lambda row: int(row["pv_events"]))
    low_pv = min(daily, key=lambda row: int(row["pv_events"]))
    peak_uv = max(daily, key=lambda row: int(row["uv_pv"]))
    peak_buy = max(daily, key=lambda row: int(row["buy_events"]))
    peak_buyers = max(daily, key=lambda row: int(row["buyer_users"]))
    daily_pv_per_uv = [float(row["pv_per_uv_pv"]) for row in daily]
    daily_buy_per_buyer = [float(row["buy_events_per_buyer"]) for row in daily]
    growth_by_date = {row["activity_date"]: row for row in growth}
    dec1_to_dec2 = growth_by_date[peak_pv["activity_date"]]
    last_day_growth = growth_by_date[daily[-1]["activity_date"]]
    assert int(dec1_to_dec2["pv_events"]) == int(peak_pv["pv_events"])
    assert float(dec1_to_dec2["pv_dod_pct"]) > 0 and float(dec1_to_dec2["buy_dod_pct"]) > 0
    assert int(last_day_growth["pv_events"]) == int(daily[-1]["pv_events"])

    lines: list[str] = []
    lines += ["# 03 · 流量与整体 KPI", ""]
    lines += [
        "> 数据：`ub`，清洗后 100,095,182 行（去重；北京时间 2017-11-25 00:00:00 ≤ dt < 2017-12-04 00:00:00；四类合法行为）。",
        "> SQL：`sql/03_kpi.sql`。运行 `python src/make_figures.py` 出图，运行 `python src/kpi_report.py` 生成本报告；原始查询结果在 `reports/tables/03_*.csv`。",
        "",
        "## 口径先写清",
        "",
        "- **PV**：`behavior_type = 'pv'` 的记录条数，是事件计数，不是人数。",
        "- **UV_pv（本报告主 UV 口径）**：在观察期内至少有一次 `pv` 的去重 `user_id` 数。**UV_all_active（另一口径）**：至少有一次 `pv/fav/cart/buy` 任一种行为的去重 `user_id` 数。二者不可互换。",
        "- **人均 PV**：分子是 PV 事件数，分母必须说明。报告给“全期 PV 事件数 ÷ 全期去重 PV 用户数”，日表给“当日 PV 事件数 ÷ 当日去重 PV 用户数”；两种分母不同，不能直接对比大小。",
        "- **购买次数 / 购买用户数**：分别为 `buy` 事件数、至少有一次 `buy` 的去重用户数；所有事件占比只是结构描述，**不是转化率、留存率或因果效果**。",
        "",
        "## 1 · 整体 KPI",
        "",
    ]
    lines += markdown_table(
        ["指标", "实测值", "口径 / 备注"],
        [
            ["合法行为事件总数", comma(overall["total_events"]), "清洗后 `ub` 所有行"],
            ["PV 事件数", comma(overall["pv_events"]), "`behavior_type = 'pv'` 的条数"],
            ["UV_pv（主口径）", comma(overall["uv_pv"]), "全期有至少一次 PV 的去重用户"],
            ["UV_all_active（对照口径）", comma(overall["uv_all_active"]), "全期任一种合法行为去重用户"],
            ["全活跃但从未 PV 的用户", comma(overall["all_active_but_no_pv_users"]), "UV_all_active − UV_pv；不能忽略口径差"],
            ["购买事件数", comma(overall["buy_events"]), "`behavior_type = 'buy'` 的条数"],
            ["购买用户数", comma(overall["buyer_users"]), "全期至少有一次 buy 的去重用户"],
            ["全期人均 PV（以 UV_pv 为分母）", f"{float(overall['pv_per_uv_pv']):.2f}", "9 天累计 PV ÷ 9 天去重 PV 用户"],
            ["全期人均 PV（以 UV_all_active 为分母）", f"{float(overall['pv_per_uv_all_active']):.2f}", "仅用于口径对照"],
            ["全期每个购买用户的购买次数", f"{float(overall['buy_events_per_buyer']):.2f}", "购买事件数 ÷ 去重购买用户数"],
        ],
        right={1},
    )
    lines += [
        "",
        f"**口径提醒**：全期 UV_pv 为 **{comma(overall['uv_pv'])}**，全活跃 UV 为 **{comma(overall['uv_all_active'])}**，后者多出 **{comma(overall['all_active_but_no_pv_users'])}** 人。若结论写“活跃用户约 98.8 万”应说明用了全部行为；若写“PV 用户约 98.4 万”则用主口径。每日表中的 UV 不可相加得到全期 UV。",
        "",
        "## 2 · 行为结构",
        "",
    ]
    lines += markdown_table(
        ["行为", "事件数", "占全部合法行为"],
        [[row["behavior_type"], comma(row["event_count"]), pct(row["pct_of_events"])] for row in behaviors],
        right={1, 2},
    )
    lines += [
        "",
        f"`pv` 占 **{pct(behaviors[0]['pct_of_events'])}**，是主要日志量；`cart` 事件多于 `fav`。这些比例的分母都是全部事件数，阶段 4 才能谈用户是否经历了漏斗步骤。",
        "",
        "## 3 · 每日流量与购买",
        "",
    ]
    daily_table = []
    for row in daily:
        daily_table.append([
            text(row["activity_date"]), WEEKDAY_CN.get(row["weekday_name"], row["weekday_name"]),
            comma(row["pv_events"]), comma(row["uv_pv"]), f"{float(row['pv_per_uv_pv']):.2f}",
            comma(row["buy_events"]), comma(row["buyer_users"]), f"{float(row['buy_events_per_buyer']):.2f}",
        ])
    lines += markdown_table(
        ["日期", "星期", "PV 事件数", "UV_pv", "当日人均 PV", "购买事件数", "购买用户数", "每购买用户购买次数"],
        daily_table,
        right={2, 3, 4, 5, 6, 7},
    )
    lines += [
        "",
        f"**对账**：逐日 PV / fav / cart / buy 四个事件数分别加总为 {comma(recon['pv_from_daily'])} / {comma(recon['fav_from_daily'])} / {comma(recon['cart_from_daily'])} / {comma(recon['buy_from_daily'])}，均与总表一致。"
        f"UV 是“每日去重”人数，跨日不可相加；例如每日 UV_pv 之和为 {comma(sum(int(row['uv_pv']) for row in daily))}，大于全期 UV_pv {comma(overall['uv_pv'])}，因为同一用户可在多天回访，不是对账错误。",
        "",
        "![每日流量与购买趋势](../figures/01_daily_traffic.png)",
        "",
        "*图 01 · 上：每日 PV 事件数与 PV 活跃用户 UV（右轴）；下：每日购买事件数与购买用户数（右轴）。双轴量纲不同，不应按视觉高度直接比较两条线。*",
        "",
        "## 4 · 数据支持的发现（观察 ≠ 因果）",
        "",
        f"**发现 1 · 抬升集中在窗口末尾 12-02、12-03。** 全期 PV 最高是 {text(peak_pv['activity_date'])}（{comma(peak_pv['pv_events'])} 次、UV_pv {comma(peak_pv['uv_pv'])}），最低是 {text(low_pv['activity_date'])}（{comma(low_pv['pv_events'])} 次）。"
        f"12-01 → 12-02 的 PV 日变幅为 **+{float(dec1_to_dec2['pv_dod_pct']):.2f}%**，购买事件数日变幅为 **+{float(dec1_to_dec2['buy_dod_pct']):.2f}%**；"
        f"12-03 较 12-02 的 PV 变幅为 {float(last_day_growth['pv_dod_pct']):+.2f}%，购买事件数变幅为 {float(last_day_growth['buy_dod_pct']):+.2f}%。首日 {text(first_last['first_date'])} 到末日 {text(first_last['last_date'])}："
        f"PV {comma(first_last['first_pv'])} → {comma(first_last['last_pv'])}（**{float(first_last['pv_change_pct']):+.2f}%**），购买事件数 {comma(first_last['first_buy'])} → {comma(first_last['last_buy'])}（**{float(first_last['buy_change_pct']):+.2f}%**），购买用户数 {comma(first_last['first_buyers'])} → {comma(first_last['last_buyers'])}（**{float(first_last['buyer_users_change_pct']):+.2f}%**）。这是相邻观察日间的描述性变化，不能外推为长期趋势。",
        "",
        f"**发现 2 · 从事件数分解看，流量抬升主要伴随 PV 活跃用户数增长，而不是人均 PV 提高。** 用首尾两个完整周末做粗对照：11-25～11-26 与 12-02～12-03 都由周六、周日组成，日期结构相同。"
        f"两天 PV 合计 {comma(weekend['first_weekend_pv'])} → {comma(weekend['last_weekend_pv'])}（**{float(weekend['pv_change_pct']):+.2f}%**），"
        f"日均 PV 活跃用户 {float(weekend['first_weekend_avg_daily_uv_pv']):,.0f} → {float(weekend['last_weekend_avg_daily_uv_pv']):,.0f}（**{float(weekend['uv_change_pct']):+.2f}%**），"
        f"而日均“当日 PV ÷ 当日 UV_pv”反而从 {float(weekend['first_weekend_avg_daily_pv_per_uv']):.2f} 变为 {float(weekend['last_weekend_avg_daily_pv_per_uv']):.2f}（**{float(weekend['pv_per_uv_change_pct']):+.2f}%**）。"
        f"同时，两天购买事件数 {comma(weekend['first_weekend_buy'])} → {comma(weekend['last_weekend_buy'])}（**{float(weekend['buy_change_pct']):+.2f}%**），日均购买用户数 {float(weekend['first_weekend_avg_daily_buyers']):,.0f} → {float(weekend['last_weekend_avg_daily_buyers']):,.0f}（**{float(weekend['buyers_change_pct']):+.2f}%**）。"
        f"全期每日人均 PV（除以当日 UV_pv）范围为 {min(daily_pv_per_uv):.2f}～{max(daily_pv_per_uv):.2f}，每日每个购买用户购买次数为 {min(daily_buy_per_buyer):.2f}～{max(daily_buy_per_buyer):.2f}，均较平稳。业务解读：这次流量抬升更像活跃用户规模扩大，而非单个用户浏览强度提高；这是对首尾两个周末的描述性对照，不能排除其他同期因素。",
        "",
        f"**发现 3 · “双 12 预热 / 周末效应”只能作为待验证猜测。** 12-02、12-03 确实是周六、周日且靠近双 12，流量和购买均在 12-02 达到峰值（购买峰值 {comma(peak_buy['buy_events'])} 次、购买用户峰值 {comma(peak_buyers['buyer_users'])} 人，均为 {text(peak_buy['activity_date'])}；UV 峰值为 {text(peak_uv['activity_date'])} 的 {comma(peak_uv['uv_pv'])} 人）。"
        "但数据只有 2017-11-25～12-03 这 9 天，没有促销投放、活动日历、对照组或更长历史；前一个周末 11-25～11-26 同样是周末却更低，因此不能把抬升单独归因于周末，也不能证明是“双 12 预热”。可写“与双 12 预热窗口重合，疑似相关，待验证”，不可写“预热导致增长”。",
        "",
        "## 5 · 复现",
        "",
        "```powershell",
        r".\.venv\Scripts\python.exe src\make_figures.py   # 跑 SQL 并生成 figures\01_daily_traffic.png",
        r".\.venv\Scripts\python.exe src\kpi_report.py     # 重跑阶段 3 查询，写结果表与本报告",
        "```",
        "",
    ]

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {args.report}", flush=True)
    print("HEADLINE", {
        "pv": overall["pv_events"], "uv_pv": overall["uv_pv"], "uv_all": overall["uv_all_active"],
        "peak_pv_date": str(peak_pv["activity_date"]), "pv_dod_dec2": dec1_to_dec2["pv_dod_pct"],
    }, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
