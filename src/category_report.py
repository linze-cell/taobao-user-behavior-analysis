"""Run Stage 8 category SQL, save audit tables, and write reports/08_category.md."""

from __future__ import annotations

import argparse
import csv
from collections import OrderedDict
from pathlib import Path

import duckdb

from profile_data import comma, markdown_table
from sql_runner import load_named_queries, run_query


ROOT = Path(__file__).resolve().parents[1]
THRESHOLD = 1000


def rows_as_dicts(results, name: str) -> list[dict]:
    columns, rows = results[name]
    return [dict(zip(columns, row)) for row in rows]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "clean" / "ub.duckdb")
    parser.add_argument("--sql", type=Path, default=ROOT / "sql" / "08_category.sql")
    parser.add_argument("--report", type=Path, default=ROOT / "reports" / "08_category.md")
    parser.add_argument("--tables", type=Path, default=ROOT / "reports" / "tables")
    args = parser.parse_args()
    if not args.db.exists():
        raise FileNotFoundError(f"{args.db} not found. Run src/build_db.py first.")

    conn = duckdb.connect(str(args.db))
    conn.execute("SET threads=8")
    conn.execute("SET memory_limit='6GB'")
    temp_dir = args.db.parent / "tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    conn.execute(f"SET temp_directory='{temp_dir.as_posix()}'")
    results: OrderedDict[str, tuple[list[str], list[tuple]]] = OrderedDict()
    for name, sql in load_named_queries(args.sql).items():
        columns, rows = run_query(conn, sql)
        results[name] = (columns, rows)
        if name.startswith("_"):
            print(f"{name}: setup ({len(rows)} row(s) returned)", flush=True)
            continue
        args.tables.mkdir(parents=True, exist_ok=True)
        with (args.tables / f"08_{name}.csv").open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            writer.writerows(rows)
        print(f"{name}: {len(rows)} row(s)", flush=True)
    conn.close()

    overview = rows_as_dicts(results, "category_overview")[0]
    top_buy = rows_as_dicts(results, "top10_by_buy_events")
    top_ratio = rows_as_dicts(results, "top10_by_event_ratio_pv_ge_1000")
    naive = rows_as_dicts(results, "naive_top_event_ratio_unfiltered")
    sensitivity = rows_as_dicts(results, "ratio_threshold_sensitivity")
    ratio_dist = rows_as_dicts(results, "ratio_distribution_pv_ge_1000")[0]
    concentration = rows_as_dicts(results, "buy_event_concentration")
    recon = rows_as_dicts(results, "category_metric_reconciliation")[0]

    total_buys = int(overview["total_buy_events"])
    total_pv = int(overview["total_pv_events"])
    categories = int(overview["categories_in_clean"])
    eligible = int(overview["categories_pv_ge_1000"])
    assert total_buys == 2015807 and total_pv == 89660671
    assert categories == 9437 and int(overview["raw_categories"]) == 9439
    assert int(overview["clean_minus_raw_categories"]) == -2
    assert int(overview["categories_with_pv"]) == 9405 and int(overview["categories_with_buy"]) == 7097
    assert int(overview["buy_categories_without_pv"]) == 12 and int(overview["buy_events_in_no_pv_categories"]) == 18
    assert eligible == 3185 and int(ratio_dist["eligible_categories"]) == eligible
    assert int(ratio_dist["eligible_with_buy"]) == 3179
    assert abs(float(overview["pct_categories_pv_ge_1000"]) - 100.0 * eligible / categories) < 0.0001
    assert abs(float(overview["pct_pv_events_covered_by_pv_ge_1000"]) - 100.0 * int(overview["pv_events_in_pv_ge_1000"]) / total_pv) < 0.0001
    assert abs(float(overview["pct_buy_events_covered_by_pv_ge_1000"]) - 100.0 * int(overview["buy_events_in_pv_ge_1000"]) / total_buys) < 0.0001
    assert int(recon["categories"]) == categories
    assert int(recon["pv_events"]) == int(recon["pv_in_ub"]) == total_pv
    assert int(recon["buy_events"]) == int(recon["buy_in_ub"]) == total_buys
    assert int(recon["fav_events"]) == int(recon["fav_in_ub"]) == 2888258
    assert int(recon["cart_events"]) == int(recon["cart_in_ub"]) == 5530446
    assert int(recon["null_category_rows"]) == 0

    assert len(top_buy) == 10 and [int(row["purchase_rank"]) for row in top_buy] == list(range(1, 11))
    assert all(int(top_buy[i]["buy_events"]) >= int(top_buy[i + 1]["buy_events"]) for i in range(9))
    cumulative = 0
    for row in top_buy:
        buys = int(row["buy_events"])
        cumulative += buys
        assert abs(float(row["buy_event_share_pct"]) - 100.0 * buys / total_buys) < 0.0001
        assert abs(float(row["cumulative_buy_event_share_pct"]) - 100.0 * cumulative / total_buys) < 0.0001
        assert abs(float(row["buy_to_pv_event_pct"]) - 100.0 * buys / int(row["pv_events"])) < 0.0001
        assert int(row["pv_events"]) > 0 and int(row["buyer_users"]) > 0
    top10_buy_share = 100.0 * cumulative / total_buys
    assert int(top_buy[0]["category_id"]) == 1464116 and int(top_buy[0]["buy_events"]) == 34589

    assert len(top_ratio) == 10 and [int(row["ratio_rank"]) for row in top_ratio] == list(range(1, 11))
    assert all(int(row["pv_events"]) >= THRESHOLD for row in top_ratio)
    ratios = [float(row["buy_to_pv_event_pct"]) for row in top_ratio]
    assert ratios == sorted(ratios, reverse=True)
    for row in top_ratio:
        assert abs(float(row["buy_to_pv_event_pct"]) - 100.0 * int(row["buy_events"]) / int(row["pv_events"])) < 0.0001
        assert int(row["buyer_users"]) > 0 and int(row["pv_users"]) > 0
    assert int(top_ratio[0]["category_id"]) == 1030192 and int(top_ratio[0]["pv_events"]) == 1195 and int(top_ratio[0]["buy_events"]) == 1183
    assert bool(top_ratio[0]["buyer_users_exceed_pv_users"]) is True
    assert int(top_ratio[0]["buyer_users"]) == 857 and int(top_ratio[0]["pv_users"]) == 713

    assert len(naive) == 5 and all(int(row["pv_events"]) > 0 for row in naive)
    assert int(naive[0]["pv_events"]) == 7 and int(naive[0]["buy_events"]) == 775 and float(naive[0]["buy_to_pv_event_pct"]) > 10000
    assert [int(row["min_pv_events"]) for row in sensitivity] == [1, 100, 1000, 10000]
    assert [int(row["eligible_categories"]) for row in sensitivity] == [9405, 5831, 3185, 906]
    assert abs(float(sensitivity[2]["buy_event_coverage_pct"]) - float(overview["pct_buy_events_covered_by_pv_ge_1000"])) < 0.0001
    assert abs(float(sensitivity[2]["max_event_ratio_pct"]) - float(ratio_dist["max_pct"])) < 0.0001
    max_ratio_at_1 = float(sensitivity[0]["max_event_ratio_pct"])
    max_ratio_at_10000 = float(sensitivity[-1]["max_event_ratio_pct"])
    assert abs(max_ratio_at_1 - float(naive[0]["buy_to_pv_event_pct"])) < 1.0
    assert [int(row["top_n"]) for row in concentration] == [10, 100, 1000]
    assert abs(float(concentration[0]["buy_event_share_pct"]) - top10_buy_share) < 0.0001
    top_buy_ratios = [float(row["buy_to_pv_event_pct"]) for row in top_buy]

    lines: list[str] = []
    lines += ["# 08 · 类目维度：购买 Top10 与带最小样本阈值的事件比值", ""]
    lines += [
        "> 数据：清洗后的 `ub`，100,095,182 行合法行为；按原始 `category_id` 聚合；时间是北京时间 9 日窗口。只有类目 ID，**没有类目名称、价格、毛利、商品维表**。",
        "> SQL：`sql/08_category.sql`；原始结果表在 `reports/tables/08_*.csv`。运行 `python src/make_figures.py` 生成 [类目图](../figures/07_category_analysis.png)，运行 `python src/category_report.py` 重跑本报告。",
        "",
        "## 口径与边界（先读）",
        "",
        "- **购买 Top10**：按该 `category_id` 的 `buy` 事件条数从高到低排序；并列时用 `category_id` 升序保证可复现。事件数不是买家数、订单数或销售额。",
        "- **类目事件比值**：`buy_events ÷ pv_events × 100%`，其中两者都是该类目的行为记录条数。它是**事件次数比**，不是“看过就购买的概率”，也不是按用户去重、带先后顺序的转化率；可能超过 100%，因为购买不必先有同类目 PV。不能据此做因果判断。",
        f"- **最小样本阈值**：事件比值榜先要求该类目期内 `pv_events ≥ {THRESHOLD}`，再按比值降序；并列依次比较购买次数与类目 ID。阈值用于避免极小分母造成误导，不是统计显著性检验。",
        "- 只有 `category_id`，本报告不编造类目名（不把内部 ID 猜成“女装/手机”等）；无法计算客单价、GMV、利润或退款，也不把类目 ID 排名解释为盈利能力。",
        "",
        "## 结论摘要",
        "",
        f"- 清洗后有 **{comma(categories)}** 个不同 `category_id`（原始表 {comma(overview['raw_categories'])} 个，窗口/去重后少 2 个）；有 PV 的 {comma(overview['categories_with_pv'])} 个、有购买的 {comma(overview['categories_with_buy'])} 个。",
        f"- **购买 Top10 类目贡献了 {top10_buy_share:.2f}% 的购买次数**；Top100 占 {float(concentration[1]['buy_event_share_pct']):.2f}%，Top1000 占 {float(concentration[2]['buy_event_share_pct']):.2f}%。购买较分散，不能只盯头部 10 个类目。",
        f"- 购买次数第 1 的类目是 **`1464116`**：{comma(top_buy[0]['buy_events'])} 次购买（占全部 {float(top_buy[0]['buy_event_share_pct']):.4f}%）、{comma(top_buy[0]['pv_events'])} 次 PV，事件比值 **{float(top_buy[0]['buy_to_pv_event_pct']):.4f}%**。购买 Top10 内部的事件比值从 **{min(top_buy_ratios):.4f}% 到 {max(top_buy_ratios):.4f}%**，买得多不等于事件比值高。",
        f"- **加 PV≥{THRESHOLD} 阈值后，事件比值第一是 `1030192`：98.9958%**（PV {comma(top_ratio[0]['pv_events'])}、购买 {comma(top_ratio[0]['buy_events'])}）。但这个类目的 PV 用户只有 **{comma(top_ratio[0]['pv_users'])}**，购买用户却 **{comma(top_ratio[0]['buyer_users'])}**，买家数大于 PV 用户数——再次证明该比值不是用户转化率，不能把它称为“最高转化类目”并据此下结论。",
        f"- 未设阈值时，类目 `{naive[0]['category_id']}` 只有 **{naive[0]['pv_events']} 次 PV**、却有 **{naive[0]['buy_events']} 次购买**，事件比值飙到 **{float(naive[0]['buy_to_pv_event_pct']):,.2f}%**；这类小分母会令比值剧烈波动、不可靠，所以榜单必须加阈值并保留敏感性。",
        "",
        "## 1 · 类目规模、样本阈值与覆盖率",
        "",
    ]
    lines += markdown_table(
        ["类目总览（清洗后）", "实测值"],
        [
            ["不同 category_id 数", comma(categories)],
            ["原始表 category_id 数（对照）", comma(overview["raw_categories"])],
            ["有 PV 的类目", comma(overview["categories_with_pv"])],
            ["有购买的类目", comma(overview["categories_with_buy"])],
            ["有购买但全期没有同类目 PV 的类目", f"{overview['buy_categories_without_pv']}（对应 {overview['buy_events_in_no_pv_categories']} 次购买）"],
            [f"PV 事件数 ≥ {THRESHOLD} 的类目", comma(eligible) + f"（占全部类目 {float(overview['pct_categories_pv_ge_1000']):.2f}%）"],
            ["这些类目覆盖的 PV 事件", f"{float(overview['pct_pv_events_covered_by_pv_ge_1000']):.2f}%"],
            ["这些类目覆盖的购买事件", f"{float(overview['pct_buy_events_covered_by_pv_ge_1000']):.2f}%"],
            ["全部类目 PV / 购买事件合计", f"{comma(total_pv)} / {comma(total_buys)}"],
        ],
        right={1},
    )
    lines += ["", "阈值敏感性（只改变事件比值所需的最小 PV 数；其余口径不变）：", ""]
    lines += markdown_table(
        ["最小 PV 阈值", "入围类目数", "其中有购买的类目", "入围购买事件数", "覆盖全部购买事件", "榜内最大事件比值"],
        [[comma(row["min_pv_events"]), comma(row["eligible_categories"]), comma(row["eligible_categories_with_buy"]), comma(row["eligible_buy_events"]), f"{float(row['buy_event_coverage_pct']):.4f}%", f"{float(row['max_event_ratio_pct']):,.2f}%" if row["min_pv_events"] != 1000 else f"{float(row['max_event_ratio_pct']):.4f}%"] for row in sensitivity],
        right={0, 1, 2, 3, 4, 5},
    )
    lines += [
        "",
        f"**阈值选择**：PV≥{THRESHOLD} 保留 {comma(eligible)} 个类目（占 {float(overview['pct_categories_pv_ge_1000']):.2f}% 类目），覆盖 {float(overview['pct_buy_events_covered_by_pv_ge_1000']):.2f}% 的购买事件；把阈值提高到 10000 后最大事件比值从 {float(sensitivity[2]['max_event_ratio_pct']):.2f}% 降到 {max_ratio_at_10000:.2f}%，但只剩 {comma(sensitivity[3]['eligible_categories'])} 个类目、覆盖 {float(sensitivity[3]['buy_event_coverage_pct']):.2f}% 的购买事件。阈值越高越保守、但会丢掉更多小额类目；本报告以 {THRESHOLD} 为可复核的主筛选，并建议任何运营动作以更严样本或实验验证。",
        "",
        f"另有 **{overview['buy_categories_without_pv']}** 个类目有购买却全期无 PV（合计 {overview['buy_events_in_no_pv_categories']} 次购买，占全部购买 {float(overview['pct_buy_events_in_no_pv_categories']):.6f}%），其 buy/pv 分母为 0、比值未定义，榜单中排除而不是当作 0% 或无穷大。",
        "",
        "## 2 · 购买次数 Top10 类目",
        "",
    ]
    top_buy_rows = []
    for row in top_buy:
        top_buy_rows.append([
            f"#{row['purchase_rank']}", f"`{row['category_id']}`", comma(row["buy_events"]), comma(row["pv_events"]), comma(row["buyer_users"]),
            f"{float(row['buy_to_pv_event_pct']):.4f}%", f"{float(row['buy_event_share_pct']):.4f}%", f"{float(row['cumulative_buy_event_share_pct']):.4f}%",
        ])
    lines += markdown_table(["购买排名", "category_id", "购买事件数", "PV 事件数", "购买用户数", "事件比值 buy/pv", "占全部购买", "TopN 累计占全部购买"], top_buy_rows, right={2, 3, 4, 5, 6, 7})
    lines += [
        "",
        f"**观察**：买得最多的 `1464116` 有 {comma(top_buy[0]['buy_events'])} 次购买、事件比值 {float(top_buy[0]['buy_to_pv_event_pct']):.4f}%；榜内事件比值最高的是 `{next(row['category_id'] for row in top_buy if float(row['buy_to_pv_event_pct']) == max(top_buy_ratios))}`（{max(top_buy_ratios):.4f}%），最低的是 `{next(row['category_id'] for row in top_buy if float(row['buy_to_pv_event_pct']) == min(top_buy_ratios))}`（{min(top_buy_ratios):.4f}%）。"
        f"购买次数反映规模，事件比值反映两类日志的相对频次，两者不是同一排名；`category_id` 本身没有业务名称，不能在不查维表的情况下猜它是哪类商品。",
        "",
        "购买集中度（按购买次数降序累计）：",
        "",
    ]
    lines += markdown_table(
        ["头部类目数", "其中有购买的类目数", "头部购买事件数", "占全部购买事件"],
        [[comma(row["top_n"]), comma(row["categories_with_buy_in_top_n"]), comma(row["buy_events_in_top_n"]), f"{float(row['buy_event_share_pct']):.2f}%"] for row in concentration],
        right={0, 1, 2, 3},
    )
    lines += [
        "",
        "## 3 · 加 PV 阈值后的事件比值 Top10",
        "",
        f"入围条件：期内该类目 PV 事件数 ≥ {THRESHOLD}。全量 {comma(eligible)} 个入围类目的事件比值分布：中位数 **{float(ratio_dist['median_pct']):.4f}%**、P75 {float(ratio_dist['p75_pct']):.4f}%、P90 {float(ratio_dist['p90_pct']):.4f}%、P95 {float(ratio_dist['p95_pct']):.4f}%；Top10 的最低值为 {min(ratios):.4f}%，明显位于右尾。",
        "",
    ]
    ratio_rows = []
    for row in top_ratio:
        ratio_rows.append([
            f"#{row['ratio_rank']}", f"`{row['category_id']}`", comma(row["pv_events"]), comma(row["pv_users"]), comma(row["buy_events"]), comma(row["buyer_users"]),
            f"{float(row['buy_to_pv_event_pct']):.4f}%", "是" if row["buyer_users_exceed_pv_users"] else "否",
        ])
    lines += markdown_table(["比值排名", "category_id", "PV 事件数", "PV 用户数", "购买事件数", "购买用户数", "事件比值 buy/pv", "购买用户数 > PV 用户数？"], ratio_rows, right={2, 3, 4, 5, 6})
    lines += [
        "",
        "**怎样解读这份榜**：这是满足样本阈值后事件比值最高的候选类目清单，不是“转化最好/最赚钱”的排行榜。头名 `1030192` 的事件比值 {:.4f}% 很高，但 PV {:,} 次、购买 {:,} 次，总体购买事件与 PV 事件同量级，且 {:,} 名购买用户多于 {:,} 名 PV 用户；很可能有用户未在同一类目 PV 就直接购买、类目记录/归类差异或少量高频购买，本数据无法判定哪一种是主因。阈值 {}+只是去掉最极端的小分母，不把事件比值变成用户概率。".format(float(top_ratio[0]["buy_to_pv_event_pct"]), int(top_ratio[0]["pv_events"]), int(top_ratio[0]["buy_events"]), int(top_ratio[0]["buyer_users"]), int(top_ratio[0]["pv_users"]), THRESHOLD),
        "",
        "### 不设阈值时会错成什么样（仅作反例）",
        "",
    ]
    lines += markdown_table(
        ["category_id", "PV 事件数", "购买事件数", "未过滤事件比值"],
        [[f"`{row['category_id']}`", comma(row["pv_events"]), comma(row["buy_events"]), f"{float(row['buy_to_pv_event_pct']):,.2f}%"] for row in naive],
        right={1, 2, 3},
    )
    lines += [
        "",
        f"未过滤榜首的分子分母极不成比例（{naive[0]['pv_events']} 次 PV、{naive[0]['buy_events']} 次购买，比值超过 10,000%），显然不能当“购买概率”。问题不在于是否存在直接购买，而在于把两个**事件计数**的比当作概率；本报告加阈值只是缓解，正确主口径仍应是阶段 4 的用户级/时序口径。",
        "",
        "![类目购买Top10与阈值后事件比值Top10](../figures/07_category_analysis.png)",
        "",
        "*图 07 · A 为购买次数 Top10 类目（柱端标注购买事件数与占全部购买比例）；B 为 PV≥1000 的事件比值 Top10（柱端标注比值，标签含 PV 与购买事件数、购买用户数）。颜色用于区分排名/面板；类目只有 ID，无名称。两幅排行榜口径不同：A 看规模，B 受阈值与事件计数影响，不能把 B 直接叫用户转化率。*",
        "",
        "## 4 · 结论、建议与局限",
        "",
        "- **规模视角**：Top10 仅贡献 {:.2f}% 购买次数，Top100 占 {:.2f}%，Top1000 占 {:.2f}%。运营资源不应只根据 Top10 购买量排序；长尾类目同样贡献近半购买，需按分层策略配置。".format(top10_buy_share, float(concentration[1]["buy_event_share_pct"]), float(concentration[2]["buy_event_share_pct"])),
        "- **事件比值视角**：在 PV≥1000 的类目里，Top10 的事件比值均不低于 {:.2f}%，但它们更像进一步排查的候选池——先做用户级漏斗、验证类目记录一致性、检查是否直接购买/重复购买导致高比值，再决定促销或页面优化资源；不要把它们直接写成“高转化高价值类目”。".format(min(ratios)),
        "- **方法与数据局限**：① `buy/pv` 是事件次数比，非用户转化、非因果；② 类目没有名称、无价格/毛利/退款/成本，不能算 GMV、利润、ROI 或客单价，也不能给出具体品类运营策略；③ 阈值改变榜单，PV≥10000 时最大比值降至 {:.2f}% 且只覆盖 {:.2f}% 购买。本报告选择 PV≥1000 并同时公开敏感性。④ 类目 ID 的内部口径不可从本数据验证；可能有商品被归到不同类目或直接购买，需外部类目维表才可命名和核实。".format(max_ratio_at_10000, float(sensitivity[3]["buy_event_coverage_pct"])),
        "",
        "**若继续分析**：在拿到商品/类目维表与价格后，可做类目用户级转化、价格带、毛利贡献与退款率；只有当前数据时，建议把类目结果作为“去哪里进一步验证”的线索，而不是最终经营结论。",
        "",
        "## 5 · 复现",
        "",
        "```powershell",
        r".\.venv\Scripts\python.exe src\make_figures.py    # 生成 figures\07_category_analysis.png（也重生成其他图）",
        r".\.venv\Scripts\python.exe src\category_report.py  # 重跑阶段 8 查询、结果表与本报告",
        "```",
        "",
    ]

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {args.report}", flush=True)
    print("HEADLINE", {"categories": categories, "eligible": eligible, "top10_buy_share_pct": round(top10_buy_share, 4), "top_ratio_category": top_ratio[0]["category_id"], "top_ratio_pct": top_ratio[0]["buy_to_pv_event_pct"]}, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
