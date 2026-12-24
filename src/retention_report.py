"""Run Stage 6 repeat-purchase and cohort-retention SQL, save tables, and write reports/06_retention.md."""

from __future__ import annotations

import argparse
import csv
from collections import OrderedDict
from pathlib import Path

import duckdb

from profile_data import comma, markdown_table, text
from sql_runner import load_named_queries, run_query


ROOT = Path(__file__).resolve().parents[1]
WEEKDAY_CN = {"Monday": "周一", "Tuesday": "周二", "Wednesday": "周三", "Thursday": "周四", "Friday": "周五", "Saturday": "周六", "Sunday": "周日"}


def rows_as_dicts(results, name: str) -> list[dict]:
    columns, rows = results[name]
    return [dict(zip(columns, row)) for row in rows]


def one(values: list[dict], key: str, value) -> dict:
    return next(row for row in values if row[key] == value)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "clean" / "ub.duckdb")
    parser.add_argument("--sql", type=Path, default=ROOT / "sql" / "06_retention.sql")
    parser.add_argument("--report", type=Path, default=ROOT / "reports" / "06_retention.md")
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
        if name.startswith("_") or name == "retention_panel":
            # _build helpers; retention_panel is re-selected below under its public name.
            if name.startswith("_"):
                print(f"{name}: setup ({len(rows)} row(s) returned)", flush=True)
                continue
        args.tables.mkdir(parents=True, exist_ok=True)
        with (args.tables / f"06_{name}.csv").open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            writer.writerows(rows)
        print(f"{name}: {len(rows)} row(s)", flush=True)
    conn.close()

    repeat = rows_as_dicts(results, "repeat_purchase_rates")[0]
    event_summary = rows_as_dicts(results, "event_gap_summary")[0]
    day_summary = rows_as_dicts(results, "purchase_day_gap_summary")[0]
    event_dist = rows_as_dicts(results, "event_gap_distribution")
    day_dist = rows_as_dicts(results, "purchase_day_gap_distribution")
    cohorts = rows_as_dicts(results, "cohort_sizes")
    panel = rows_as_dicts(results, "retention_panel")
    by_offset = rows_as_dicts(results, "retention_by_offset")
    detail = rows_as_dicts(results, "cohort_retention_detail")
    totals = rows_as_dicts(results, "retention_totals_check")[0]

    # Repeat purchase identities.
    buyers = int(repeat["buyer_users"])
    event_repeaters = int(repeat["event_repeaters"])
    day_repeaters = int(repeat["day_repeaters"])
    assert buyers == 672404 and event_repeaters == 443858 and day_repeaters == 370274
    assert event_repeaters - day_repeaters == int(repeat["event_repeat_single_day_users"]) == 73584
    assert buyers - event_repeaters == int(repeat["single_purchase_event_users"])
    assert abs(float(repeat["event_repeat_rate_pct"]) - 100.0 * event_repeaters / buyers) < 0.0001
    assert abs(float(repeat["day_repeat_rate_pct"]) - 100.0 * day_repeaters / buyers) < 0.0001
    assert abs(float(repeat["rate_gap_percentage_points"]) - (float(repeat["event_repeat_rate_pct"]) - float(repeat["day_repeat_rate_pct"]))) < 0.001

    # Gap distributions: same groups, same total pairs as summaries, and bucket identities.
    event_pairs = int(event_summary["adjacent_pairs"])
    day_pairs = int(day_summary["adjacent_day_pairs"])
    assert sum(int(row["adjacent_pairs"]) for row in event_dist) == event_pairs == 1343403
    assert sum(int(row["adjacent_day_pairs"]) for row in day_dist) == day_pairs == 663076
    assert int(event_summary["buyers_with_adjacent_pairs"]) == event_repeaters
    assert int(day_summary["buyers_with_adjacent_day_pairs"]) == day_repeaters
    assert [int(row["gap_days"]) for row in event_dist] == list(range(9))
    assert [int(row["gap_days"]) for row in day_dist] == list(range(1, 9))
    assert int(event_dist[0]["adjacent_pairs"]) == int(event_summary["under_24h_pairs"]) == 846852
    assert int(event_summary["zero_second_pairs"]) == 209372
    assert day_summary["min_gap_days"] == 1 and day_summary["max_gap_days"] == 8
    assert event_summary["min_gap_days"] == 0 and 8.99 <= float(event_summary["max_gap_days"]) <= 8.992
    assert abs(sum(float(row["pct_of_pairs"]) for row in event_dist) - 100.0) < 0.01
    assert abs(sum(float(row["pct_of_pairs"]) for row in day_dist) - 100.0) < 0.01
    assert int(event_summary["buyers_with_adjacent_pairs"]) - int(day_summary["buyers_with_adjacent_day_pairs"]) == 73584

    # Retention triangle and identities.
    assert int(totals["users_in_cohorts"]) == int(totals["cohort_size_sum"]) == 987991
    assert int(totals["panel_cells"]) == 45 and int(totals["day0_cohorts"]) == 9
    assert int(totals["day0_cells_equal_cohort_size"]) == 9
    assert len(cohorts) == 9 and len(panel) == 45 and len(by_offset) == 9 and len(detail) == 9
    assert sum(int(row["cohort_size"]) for row in cohorts) == 987991
    assert [int(row["day_offset"]) for row in by_offset] == list(range(9))
    cells_by_cohort: dict = {}
    for row in panel:
        cells_by_cohort.setdefault(row["cohort_day"], []).append(row)
    for cohort_row in cohorts:
        cohort_day = cohort_row["cohort_day"]
        size = int(cohort_row["cohort_size"])
        cells = cells_by_cohort[cohort_day]
        # Explicit: offsets are 0..(max_observed_day - cohort_day), all contiguous from day 0.
        max_observed_date = max(row["cohort_day"] for row in cohorts)
        max_offset = (max_observed_date - cohort_day).days
        assert [int(cell["day_offset"]) for cell in cells] == list(range(max_offset + 1))
        assert all(int(cell["cohort_size"]) == size for cell in cells)
        assert int(cells[0]["retained_users"]) == size and float(cells[0]["retention_pct"]) == 100.0
        for cell in cells:
            assert 0 <= int(cell["retained_users"]) <= size
            assert abs(float(cell["retention_pct"]) - 100.0 * int(cell["retained_users"]) / size) < 0.0001
    for offset_row in by_offset:
        offset = int(offset_row["day_offset"])
        cells = [row for row in panel if int(row["day_offset"]) == offset]
        assert len(cells) == int(offset_row["observable_cohorts"])
        assert sum(int(row["cohort_size"]) for row in cells) == int(offset_row["eligible_users"])
        assert sum(int(row["retained_users"]) for row in cells) == int(offset_row["retained_users"])
        assert abs(float(offset_row["weighted_retention_pct"]) - 100.0 * int(offset_row["retained_users"]) / int(offset_row["eligible_users"])) < 0.0001
    # Detail rows expose only observable cells and leave unavailable D+n as NULL.
    by_offset_lookup = {int(row["day_offset"]): row for row in by_offset}
    for row in detail:
        for offset, key in [(1, "d1_retention_pct"), (3, "d3_retention_pct"), (7, "d7_retention_pct")]:
            max_offset = (max(r["cohort_day"] for r in cohorts) - row["cohort_day"]).days
            if offset > max_offset:
                assert row[key] is None
            else:
                assert row[key] is not None
    total_users = int(totals["users_in_cohorts"])
    first_day_size = int(cohorts[0]["cohort_size"])
    first_two_share = 100.0 * (int(cohorts[0]["cohort_size"]) + int(cohorts[1]["cohort_size"])) / total_users

    d1 = by_offset_lookup[1]
    d3 = by_offset_lookup[3]
    d7 = by_offset_lookup[7]
    event_rate = float(repeat["event_repeat_rate_pct"])
    day_rate = float(repeat["day_repeat_rate_pct"])
    under24 = float(event_summary["under_24h_share_pct"])
    one_day_share = float(day_dist[0]["pct_of_pairs"])
    two_day_share = float(day_dist[1]["pct_of_pairs"])
    lines: list[str] = []
    lines += ["# 06 · 复购与留存：事件不等于天数，留存不是一条单调曲线", ""]
    lines += [
        "> 对象：清洗后的 `ub`，100,095,182 条合法行为，9 个完整北京时间自然日（2017-11-25～2017-12-03）。",
        "> SQL：`sql/06_retention.sql`；结果表在 `reports/tables/06_*.csv`。运行 `python src/make_figures.py` 生成 [cohort 留存热力图](../figures/03_retention_heatmap.png)，运行 `python src/retention_report.py` 重跑本报告。",
        "",
        "## 口径先写清",
        "",
        "- **购买次数 ≥ 2 的购买用户（原文式口径）**：分母是期内至少有一次 `buy` 的全部去重用户；分子是 `buy` 记录数 ≥ 2 的人。同一天买多次会被算作“复购”。",
        "- **购买天数 ≥ 2 的购买用户（按日口径）**：同样的分母；分子是去重购买自然日数 ≥ 2 的人。这里的“天”为北京时间自然日。能跨两天购买必然至少有两次购买事件，所以这一口径是本报告主推的跨日复购描述。",
        "- **相邻购买间隔两套定义**：① 事件相邻：同一用户 `buy` 记录按 `dt` 排序，相邻两笔的实际时间差换算成天；② 购买日相邻：先对用户购买日期去重，再取相邻两个购买日的自然日差。两套都只对期内可观察到的相邻对计数。",
        "- **留存 active**：当日有 `pv/fav/cart/buy` 任一合法行为（不限定购买）；同一用户同一天只算一次。cohort = 用户在观察窗内**首次观测到活跃**的日期。第 n 日留存 = 该 cohort 在 `首次活跃日 + n 天` 当天仍活跃的人数 ÷ 该 cohort 人数，是**精确第 n 日回访**，不是 n 天内累计留存；第 0 日为基准 100%。",
        "- 观察窗只有 9 天：可观察到第 0～8 日相对偏移；最大可计算偏移为 8，不是第 9 日。只展示到期的三角格子；未到期显示为缺失，不是 0。",
        "",
        "## 结论摘要",
        "",
        f"- **两种复购率差约 {float(repeat['rate_gap_percentage_points']):.2f} 个百分点。** {comma(buyers)} 名购买用户中，按购买次数 ≥ 2 算有 **{comma(event_repeaters)}** 人（**{event_rate:.2f}%**）；按购买天数 ≥ 2 算只有 **{comma(day_repeaters)}** 人（**{day_rate:.2f}%**）。差额来自 **{comma(repeat['event_repeat_single_day_users'])}** 名“同一天有多笔购买、但只出现在 1 个购买日”的用户，占事件口径复购者的 **{float(repeat['single_day_share_of_event_repeaters_pct']):.2f}%**。原文式事件次数口径不能直接解释成跨日回头客比例。",
        f"- **按事件相邻，重复购买非常短间隔。** {comma(event_pairs)} 对相邻购买事件中，**{comma(event_summary['under_24h_pairs'])} 对（{under24:.2f}%）间隔不足完整 24 小时**，其中 {comma(event_summary['zero_second_pairs'])} 对发生在同一秒（可能是同一结算拆成多笔日志/多商品多条记录；数据无法区分真实订单，不能称为订单数）。中位间隔仅 **{float(event_summary['median_gap_days']):.4f} 天 ≈ {float(event_summary['median_gap_days']) * 24:.2f} 小时**。",
        f"- **按去重购买日，间隔以 1–2 天为主。** {comma(day_summary['adjacent_day_pairs'])} 对相邻购买日中，间隔 1 天占 **{one_day_share:.2f}%**、2 天占 **{two_day_share:.2f}%**，合计 {one_day_share + two_day_share:.2f}%；中位间隔 **{float(day_summary['median_gap_days']):.0f} 天**、均值 {float(day_summary['mean_gap_days']):.2f} 天。长间隔只统计到 8 天，且受窗口右截断影响，不能视为真实长期复购周期。",
        f"- **留存按“精确哪一天回来”算，并非单调下降。** 可观测 cohort 的合并加权：次日（D1）**{float(d1['weighted_retention_pct']):.2f}%**、第 3 日（D3）**{float(d3['weighted_retention_pct']):.2f}%**、第 7 日（D7）**{float(d7['weighted_retention_pct']):.2f}%**。D7 反而高于 D1，不是留存变好，而是 D7 只有最早的 2 个 cohort 可算，且它们的第 7 日落在流量明显抬升的 12-02、12-03。数据只有 9 天，不能当长期留存曲线。",
        "",
        "## 1 · 复购率：购买次数 vs 购买天数",
        "",
    ]
    lines += markdown_table(
        ["口径", "分子定义", "复购用户数", "分母购买用户", "复购率"],
        [
            ["购买次数 ≥ 2（原文式）", "期内 `buy` 事件记录条数至少 2", comma(event_repeaters), comma(buyers), f"{event_rate:.4f}%"],
            ["购买天数 ≥ 2（按日）", "期内去重购买自然日至少 2", comma(day_repeaters), comma(buyers), f"{day_rate:.4f}%"],
        ],
        right={2, 3, 4},
    )
    lines += [
        "",
        "| 交叉核对 | 人数 | 说明 |",
        "| --- | ---: | --- |",
        f"| 购买次数 ≥ 2 且只购买过 1 个购买日 | {comma(repeat['event_repeat_single_day_users'])} | 事件口径算复购，按日口径不算；占事件口径复购者 {float(repeat['single_day_share_of_event_repeaters_pct']):.2f}% |",
        f"| 购买天数 ≥ 2 | {comma(day_repeaters)} | 必然也满足购买次数 ≥ 2，所以两种复购者差额 = {comma(event_repeaters)} − {comma(day_repeaters)} = {comma(event_repeaters - day_repeaters)} |",
        f"| 仅 1 次购买事件的购买用户 | {comma(repeat['single_purchase_event_users'])} | 两种口径都未重复；占全部购买用户 {100.0 * float(repeat['single_purchase_event_users']) / buyers:.2f}% |",
        "",
        "**解释**：两种口径并非互相否定，而是回答不同问题：购买事件次数看的是“交易/日志次数”，购买天数看的是“跨日回访购买”。由于同日多笔购买很常见，若不按天去重，容易把同一日的多次交易误读成长期复购能力。更稳妥的表述是：期内约 **{:.2f}%** 的购买用户至少在两个不同日期购买过，而按事件次数 ≥ 2 的原文式比例是 **{:.2f}%**。".format(day_rate, event_rate),
        "",
        "## 2 · 相邻购买间隔分布",
        "",
        "### 两套间隔的总体对比",
        "",
    ]
    lines += markdown_table(
        ["度量", "事件相邻（同一用户相邻 buy 记录）", "购买日相邻（去重购买日期）"],
        [
            ["相邻对总数", comma(event_pairs), comma(day_pairs)],
            ["涉及购买用户数", comma(event_summary["buyers_with_adjacent_pairs"]), comma(day_summary["buyers_with_adjacent_day_pairs"])],
            ["均值（天）", f"{float(event_summary['mean_gap_days']):.4f}", f"{float(day_summary['mean_gap_days']):.4f}"],
            ["中位数（天）", f"{float(event_summary['median_gap_days']):.4f}", f"{float(day_summary['median_gap_days']):.0f}"],
            ["最小 / 最大（天）", f"{float(event_summary['min_gap_days']):.4f} / {float(event_summary['max_gap_days']):.4f}", f"{day_summary['min_gap_days']} / {day_summary['max_gap_days']}"],
        ],
        right={1, 2},
    )
    lines += [
        "",
        f"事件相邻总对数 {comma(event_pairs)} = Σ每个买家的(购买次数−1)；购买日相邻总对数 {comma(day_pairs)} = Σ每个买家的(购买天数−1)。前者多出的相邻对全部来自同一天内的多笔购买被折叠。",
        "",
        "### 分桶分布",
        "",
        "事件间隔桶：`gap_full_days = floor((当前 buy dt − 上一笔 buy dt) 的秒数 ÷ 86400)`，即完整经过的 24 小时数向下取整；`0` 表示不足 24 小时（未必是同一自然日）。购买日间隔桶：两个相邻购买日期的自然日差（整数天，最小 1）。",
        "",
    ]
    event_map = {int(row["gap_days"]): row for row in event_dist}
    day_map = {int(row["gap_days"]): row for row in day_dist}
    gap_rows = []
    for gap in range(0, 9):
        e = event_map.get(gap)
        d = day_map.get(gap)
        gap_rows.append([
            f"{gap} 天" + ("（<24h）" if gap == 0 else ""),
            comma(e["adjacent_pairs"]) if e else "—",
            f"{float(e['pct_of_pairs']):.2f}%" if e else "—",
            comma(d["adjacent_day_pairs"]) if d else "—",
            f"{float(d['pct_of_pairs']):.2f}%" if d else "—",
        ])
    lines += markdown_table(["间隔桶", "事件相邻对", "事件占比", "购买日相邻对", "按日占比"], gap_rows, right={1, 2, 3, 4})
    lines += [
        "",
        f"**事件相邻**：{comma(event_summary['zero_second_pairs'])} 对为同一秒，{comma(event_summary['under_24h_pairs'])} 对不足 24h，占全部 {comma(event_pairs)} 对的 {under24:.2f}%。所以“按事件购买≥2”会被大量同日多笔/同秒记录抬高；这不能说成用户多日回流。",
        "",
        f"**按购买日相邻**：1 天 {one_day_share:.2f}%、2 天 {two_day_share:.2f}% 最多；3 天 {float(day_map[3]['pct_of_pairs']):.2f}%、4 天 {float(day_map[4]['pct_of_pairs']):.2f}%，再往后递减到 8 天 {float(day_map[8]['pct_of_pairs']):.2f}%。这类短间隔更接近“连续多日访问/下单”的习惯，是否由促销、比价或拆单造成无法从日志区分。",
        "",
        "**边界**：间隔分布只包含窗口内能配对的部分，早于 11-25 的购买不可见、靠近 12-03 的购买没有足够未来天数来形成长间隔，存在右截断；不能把 8 天以后“没有记录”当作不存在。事件间隔中同秒多笔还可能是结算拆单，不能当作真实订单频率。",
        "",
        "## 3 · 首次观测活跃 cohort 与留存热力图",
        "",
        "### 构建方式与样本结构",
        "",
        f"先把用户×日期去重为 {comma(totals['user_day_rows'])} 个活跃用户日，再取每个用户的最早活跃日作为 cohort，共 {comma(totals['users_in_cohorts'])} 名用户、9 个 cohort。cohort 之和等于全期活跃用户数。第 n 日留存只在这天有任意合法行为才算，且同一天多次行为只计一次。",
        "",
    ]
    cohort_table = []
    for row in cohorts:
        cohort_table.append([text(row["cohort_day"]), WEEKDAY_CN[row["weekday_name"]], comma(row["cohort_size"])])
    lines += markdown_table(["首次观测活跃日（cohort）", "星期", "cohort 人数"], cohort_table, right={2})
    lines += [
        "",
        f"**左截断与样本不均衡**：{text(cohorts[0]['cohort_day'])} 一天就有 {comma(first_day_size)} 名“首次观测活跃”用户（占 {100.0 * first_day_size / total_users:.2f}%），前两天合计占 {first_two_share:.2f}%；后面 cohort 迅速降到几百甚至个位数。这里的“首次”只是**观察窗内第一次出现**，不代表真实新注册或第一次访问；越晚出现的人越可能只是此前没有留下日志。cohort 差异很大且很小样本的格子（如 12-01 的 255 人、12-02 的 18 人、12-03 的 1 人）不适合直接比较或外推。",
        "",
        "### 可观测留存：次日 / 第 3 日 / 第 7 日",
        "",
        "下表只填该 cohort 到期的格子；`—（未到期）` 表示观察窗结束前还没到那一天，不是 0% 留存。百分比为精确第 n 日当天活跃比例。",
        "",
    ]
    detail_rows = []
    for row in detail:
        values = []
        for offset, retained_key, pct_key in [(1, "d1_retained_users", "d1_retention_pct"), (3, "d3_retained_users", "d3_retention_pct"), (7, "d7_retained_users", "d7_retention_pct")]:
            p = row[pct_key]
            if p is None:
                values.append("—（未到期）")
            else:
                values.append(f"{float(p):.2f}%（{comma(row[retained_key])} 人）")
        detail_rows.append([text(row["cohort_day"]), WEEKDAY_CN[row["weekday_name"]], comma(row["cohort_size"]), *values])
    lines += markdown_table(["cohort 首次日", "星期", "cohort 人数", "次日 D1", "第 3 日 D3", "第 7 日 D7"], detail_rows, right={2})
    lines += [
        "",
        "![首次活跃 cohort 留存热力图](../figures/03_retention_heatmap.png)",
        "",
        "*图 03 · 行是首次观测活跃日 cohort，列是相对首次日的第 n 日（0～8）。格内为该 cohort 在当天仍活跃的用户比例，行首标注 cohort 人数；浅灰空白为尚未到期/不可观测，不是 0。热力图只描述这 9 天，不代表长期留存。*",
        "",
        "### 按偏移天数汇总（合并加权与等权平均）",
        "",
        "合并加权 = Σ 当日回访人数 ÷ Σ 可观测 cohort 人数（每个用户等权）；等权平均 = 先算各 cohort 留存率再取简单平均（小 cohort 等权，容易波动）。主报告采用合并加权，等权平均仅作敏感性。",
        "",
    ]
    summary_rows = []
    for row in by_offset:
        if int(row["day_offset"]) not in (0, 1, 3, 7):
            continue
        summary_rows.append([
            f"D{int(row['day_offset'])}", comma(row["observable_cohorts"]), comma(row["eligible_users"]), comma(row["retained_users"]),
            f"{float(row['weighted_retention_pct']):.4f}%", f"{float(row['unweighted_mean_cohort_pct']):.4f}%",
            f"{float(row['min_cohort_pct']):.2f}%～{float(row['max_cohort_pct']):.2f}%",
        ])
    lines += markdown_table(["偏移", "可观测 cohort 数", "可观测用户合计", "当天活跃人数", "合并加权留存", "等权平均（敏感性）", "cohort 间范围"], summary_rows, right={1, 2, 3, 4, 5})
    lines += [
        "",
        f"- **D1 次日留存（合并加权）{float(d1['weighted_retention_pct']):.2f}%**：可算 8 个 cohort、{comma(d1['eligible_users'])} 名用户，次日仍活跃 {comma(d1['retained_users'])} 人。",
        f"- **D3 第 3 日留存（合并加权）{float(d3['weighted_retention_pct']):.2f}%**：可算 6 个 cohort、{comma(d3['eligible_users'])} 名用户。",
        f"- **D7 第 7 日留存（合并加权）{float(d7['weighted_retention_pct']):.2f}%**：只能算 {int(d7['observable_cohorts'])} 个 cohort（11-25、11-26 首次日）、{comma(d7['eligible_users'])} 名用户；这已是全量可观测样本的 {first_two_share:.2f}%，但仅两个 cohort，不能外推其他日期的新用户。",
        "",
        f"**为什么 D7 会高于 D1？** D1→D3 从 {float(d1['weighted_retention_pct']):.2f}% 到 {float(d3['weighted_retention_pct']):.2f}%（约 {float(d3['weighted_retention_pct']) - float(d1['weighted_retention_pct']):+.2f} 个百分点），但 D7 跳到 {float(d7['weighted_retention_pct']):.2f}%。看 cohort 明细：最早的 11-25 cohort 的 D7 是 {float(next(row for row in detail if text(row['cohort_day'])=='2017-11-25')['d7_retention_pct']):.2f}%，而它落在 12-02；11-26 cohort 的 D7 落在 12-03。阶段 3 已看到 12-02、12-03 的活跃用户数和事件量明显更高。也就是说，**这张图测到的是精确日期回访与当日大盘活动的混合，不是干净的留存衰减曲线**；不能写“用户第 7 天更忠诚”或“留存提升”。",
        "",
        "## 4 · 业务含义与限制",
        "",
        f"- **复购指标必须带口径**：向业务报告时优先用“购买天数 ≥ 2”描述跨日复购（**{day_rate:.2f}%**）；原文式“购买次数 ≥ 2”（**{event_rate:.2f}%**）用于和旧口径对账，并注明同日多笔占事件复购者 {float(repeat['single_day_share_of_event_repeaters_pct']):.2f}%。若目标是识别真实多次订单，需要订单号/支付流水，本数据没有。",
        "- **间隔分布可帮助确定观察节奏**：按购买日的相邻间隔以 1–2 天为主，可支持“连续几天回访/二次触达”的假设检验；但不能从间隔直接推断优惠券应在第几天发，更不能把同秒多笔当成多次真实交易。长间隔受 9 天右截断。",
        "- **留存表的用途是暴露混杂**：首次观测 cohort 受左截断影响，D1/D3/D7 是具体日历日的回访率，受周末与临近双 12 的日历效应混杂，且样本量快速缩小。可报告本窗口的精确日回访率，但应同时给出 cohort 人数、可观测天数和日历背景；不能外推成新客长期留存或活动因果效果。若重做，需要至少 14～28 天历史、真正的新用户标识和更长回访窗口；本数据这些都缺失。",
        "",
        "## 5 · 复现",
        "",
        "```powershell",
        r".\.venv\Scripts\python.exe src\make_figures.py      # 生成 figures\03_retention_heatmap.png（也重生成其他图）",
        r".\.venv\Scripts\python.exe src\retention_report.py  # 重跑阶段 6 SQL、结果表与本报告",
        "```",
        "",
    ]

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {args.report}", flush=True)
    print("HEADLINE", {
        "buyers": buyers, "event_repeat_pct": event_rate, "day_repeat_pct": day_rate,
        "D1_weighted_pct": d1["weighted_retention_pct"], "D3_weighted_pct": d3["weighted_retention_pct"],
        "D7_weighted_pct": d7["weighted_retention_pct"],
    }, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
