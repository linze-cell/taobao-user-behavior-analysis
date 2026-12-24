"""Run Stage 4 funnel SQL, save audit tables, and write reports/04_funnel.md."""

from __future__ import annotations

import argparse
import csv
from collections import OrderedDict
from pathlib import Path

import duckdb

from profile_data import comma, markdown_table, pct, text
from sql_runner import load_named_queries, run_query


ROOT = Path(__file__).resolve().parents[1]
SETUP_QUERIES = {"_build_user_funnel"}


def one(results, name: str) -> dict:
    columns, rows = results[name]
    if len(rows) != 1:
        raise AssertionError(f"{name} should return exactly one row")
    return dict(zip(columns, rows[0]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "clean" / "ub.duckdb")
    parser.add_argument("--sql", type=Path, default=ROOT / "sql" / "04_funnel.sql")
    parser.add_argument("--report", type=Path, default=ROOT / "reports" / "04_funnel.md")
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
        if name in SETUP_QUERIES:
            print(f"{name}: built helper table ({rows[0][0]:,} rows)" if rows else f"{name}: built helper table", flush=True)
            continue
        args.tables.mkdir(parents=True, exist_ok=True)
        with (args.tables / f"04_{name}.csv").open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            writer.writerows(rows)
        print(f"{name}: {len(rows)} row(s)", flush=True)
    conn.close()

    ev = one(results, "event_level_ratios")
    loose = one(results, "user_level_loose")
    full = one(results, "strict_funnel_full")
    short = one(results, "strict_funnel_24h")
    sens = one(results, "funnel_order_and_window_sensitivity")
    check = one(results, "funnel_totals_check")

    # Row identities and cross-caliber invariants.
    assert int(ev["pv_events"]) + int(ev["fav_events"]) + int(ev["cart_events"]) + int(ev["buy_events"]) == 100095182
    assert int(ev["interest_events"]) == int(ev["fav_events"]) + int(ev["cart_events"])
    assert int(loose["pv_users"]) == int(full["stage1_pv_users"]) == int(short["stage1_pv_users"]) == 984105
    assert int(loose["pv_interest_users"]) == int(loose["loose_complete_users"]) + int(loose["pv_interest_no_buy_users"])
    assert int(loose["pv_users"]) == int(loose["pv_interest_users"]) + int(loose["pv_no_interest_users"])
    assert int(loose["pv_any_buy_users"]) == int(loose["loose_complete_users"]) + int(loose["pv_direct_buy_users"])
    assert int(loose["all_buyer_users"]) == int(loose["pv_any_buy_users"]) + int(loose["buyers_without_pv"]) == 672404
    assert int(loose["all_active_users"]) == 987991
    assert int(full["stage2_pv_then_interest_users"]) == int(full["stage1_pv_users"]) - int(full["lost_pv_to_interest_users"])
    assert int(full["stage3_pv_then_interest_then_buy_users"]) == int(full["stage2_pv_then_interest_users"]) - int(full["lost_interest_to_buy_users"])
    assert int(short["stage2_pv_then_interest_within24h_users"]) == int(short["stage1_pv_users"]) - int(short["lost_pv_to_interest_users"])
    assert int(short["stage3_pv_then_interest_then_buy_within24h_users"]) == int(short["stage2_pv_then_interest_within24h_users"]) - int(short["lost_interest_to_buy_users"])
    assert int(full["stage3_pv_then_interest_then_buy_users"]) <= int(full["stage2_pv_then_interest_users"]) <= int(full["stage1_pv_users"])
    assert int(short["stage3_pv_then_interest_then_buy_within24h_users"]) <= int(short["stage2_pv_then_interest_within24h_users"]) <= int(short["stage1_pv_users"])
    assert int(short["stage3_pv_then_interest_then_buy_within24h_users"]) <= int(full["stage3_pv_then_interest_then_buy_users"])
    assert int(sens["strict_full_users"]) == int(full["stage3_pv_then_interest_then_buy_users"])
    assert int(sens["strict_24h_users"]) == int(short["stage3_pv_then_interest_then_buy_within24h_users"])
    assert int(sens["loose_complete_users"]) == int(loose["loose_complete_users"])
    assert int(sens["loose_but_not_strict_users"]) == int(sens["no_interest_strictly_after_first_pv_users"]) + int(sens["no_buy_strictly_after_eligible_interest_users"])
    assert int(sens["strict_full_users"]) + int(sens["loose_but_not_strict_users"]) == int(loose["loose_complete_users"])
    assert int(sens["strict_full_but_after_24h_users"]) == int(full["stage3_pv_then_interest_then_buy_users"]) - int(short["stage3_pv_then_interest_then_buy_within24h_users"])
    assert int(sens["pv_direct_buy_users"]) == int(loose["pv_direct_buy_users"]) == int(loose["pv_any_buy_users"]) - int(loose["loose_complete_users"])
    assert int(check["users_in_path_table"]) == int(check["distinct_users_in_ub"]) == int(loose["all_active_users"])
    assert int(check["pv_users"]) == int(check["pv_users_direct_from_ub"]) == int(loose["pv_users"])
    assert int(check["buyer_users"]) == int(check["buyer_users_direct_from_ub"]) == int(loose["all_buyer_users"])

    # Cross-check the Stage 3 totals committed as an auditable CSV.
    with (ROOT / "reports" / "tables" / "03_total_kpis.csv").open(encoding="utf-8-sig", newline="") as handle:
        stage3 = next(csv.DictReader(handle))
    assert int(stage3["pv_events"]) == int(ev["pv_events"])
    assert int(stage3["buy_events"]) == int(ev["buy_events"])
    assert int(stage3["uv_pv"]) == int(loose["pv_users"])
    assert int(stage3["uv_all_active"]) == int(loose["all_active_users"])
    assert int(stage3["buyer_users"]) == int(loose["all_buyer_users"])

    pv_users = int(loose["pv_users"])
    loose_s2 = int(loose["pv_interest_users"])
    loose_s3 = int(loose["loose_complete_users"])
    loose_loss_1 = pv_users - loose_s2
    loose_loss_2 = loose_s2 - loose_s3
    direct_share_all_buyers = 100.0 * int(loose["buyers_without_pv"]) / int(loose["all_buyer_users"])

    lines: list[str] = []
    lines += ["# 04 · 转化漏斗：事件、用户与顺序是三个问题", ""]
    lines += [
        "> 数据：`ub`，清洗后 100,095,182 行（全五列去重；北京时间 2017-11-25 00:00:00 ≤ dt < 2017-12-04 00:00:00；合法四类行为）。",
        "> SQL：`sql/04_funnel.sql`。运行 `python src/make_figures.py` 生成 [漏斗图](../figures/02_funnel.png)，运行 `python src/funnel_report.py` 重跑本报告和 `reports/tables/04_*.csv`。",
        "",
        "## 结论摘要",
        "",
        f"- **主口径：用户级宽松漏斗（不要求先后）。** 有过 PV 的 **{comma(pv_users)}** 人中，任意时间有收藏/加购 **{comma(loose_s2)}** 人（{float(loose['interest_rate_from_pv_pct']):.2f}%）；其中有购买 **{comma(loose_s3)}** 人，占前一阶段 **{float(loose['buy_rate_given_pv_and_interest_pct']):.2f}%**、占全部 PV 用户 **{float(loose['overall_conversion_pct']):.2f}%**。",
        f"- **主口径中流失最大的是第二步“收藏/加购 → 购买”。** PV→兴趣未覆盖 **{comma(loose_loss_1)}** 人（相对 PV 用户 {100.0 * loose_loss_1 / pv_users:.2f}%）；PV 且有收藏/加购的人中，未观察到购买 **{comma(loose_loss_2)}** 人，占前一阶段 **{100.0 - float(loose['buy_rate_given_pv_and_interest_pct']):.2f}%**。这里的“流失”只是未观察到下一行为，不含因果解释。",
        f"- **原文式事件相除不能代替用户转化。** 事件级 `fav+cart / pv` 只有 **{float(ev['interest_to_pv_event_pct']):.4f}%**，而用户级 PV 用户中任意时间有收藏/加购占 **{float(loose['interest_rate_from_pv_pct']):.4f}%**；两者分母单位不同。事件级 `buy / (fav+cart)` = {float(ev['buy_to_interest_event_pct']):.4f}%，也不能当作兴趣后的用户转化率。",
        f"- **不少购买不走“兴趣”步骤。** 有 PV 且有购买的用户 **{comma(loose['pv_any_buy_users'])}** 人（占 PV 用户 {float(loose['any_buy_rate_from_pv_pct']):.2f}%）；其中 **{comma(loose['pv_direct_buy_users'])}** 人有 PV 和购买但全期从未收藏/加购，占这些 PV 购买用户 **{float(loose['direct_buy_share_of_pv_buyers_pct']):.2f}%**，不会进入“必须有收藏/加购”的嵌套漏斗。",
        f"- **加上顺序和时限，漏斗会更小。** 严格时序全 9 天：{comma(full['stage1_pv_users'])} → {comma(full['stage2_pv_then_interest_users'])} → {comma(full['stage3_pv_then_interest_then_buy_users'])} 人，整体 **{float(full['overall_conversion_pct']):.2f}%**；若把整条路径限制在以首次 PV 为起点的 24 小时内，整体变为 **{float(short['overall_conversion_pct']):.2f}%**（{comma(short['stage3_pv_then_interest_then_buy_within24h_users'])} 人）。口径不同，数字不可混用。",
        "",
        "## 1 · 四种口径与为什么不能混算",
        "",
        "| 口径 | 阶段定义 | 单位 | 是否要求先后 | 时间窗 | 主要用途 |",
        "| --- | --- | --- | --- | --- | --- |",
        "| 事件级（仿原文） | pv 事件 → fav+cart 事件 → buy 事件 | 事件条数 | 否 | 全 9 天 | 与原文对账，展示口径差异 |",
        "| 用户级宽松（主口径） | 有 PV 的用户 → 其中任意时间有 fav/cart → 其中任意时间有 buy | 去重用户 | 否 | 全 9 天 | 看有多少用户触及过各行为，不受购买先后限制 |",
        "| 严格时序（全 9 天） | 存在 `pv.dt < fav/cart.dt < buy.dt` 的用户路径 | 去重用户 | 是，秒级严格递增 | 全 9 天 | 看至少完成一次有序路径的用户规模 |",
        "| 严格时序（24 小时） | 同上，但兴趣和购买都 ≤ 该用户首次观测 PV + 24h | 去重用户 | 是，秒级严格递增 | 首次 PV 起 24h | 检查短窗口归因假设的敏感性 |",
        "",
        "**原文事件级口径的具体问题（用本数据验证）：**",
        "",
        "1. **事件数相除不是转化率。** 分子和分母都是行为条数，不是同一批用户；一个高频 PV 用户可以贡献大量事件。事件数占比不能解释为“有多少人转化”。",
        f"2. **购买可以直接发生，不要求先有 fav/cart。** 在 {comma(loose['pv_any_buy_users'])} 名有 PV 的购买用户中，{comma(loose['pv_direct_buy_users'])} 人全期没有任何收藏/加购（{float(loose['direct_buy_share_of_pv_buyers_pct']):.2f}%）。把 `fav+cart` 当必经步骤会漏掉这些购买用户。另有 {comma(loose['buyers_without_pv'])} 名购买用户全期从未 PV，说明从 PV 起算的用户漏斗也不是全部购买者。",
        "3. **收藏和加购是并列备选，不是先收藏再加购的层级。** 本报告把 `fav` 或 `cart` 任一出现合为“兴趣”；它们不是必经的两个连续阶段。",
        "4. **没有用户维度和先后顺序。** 事件比值不要求同一用户经历路径，也不检查 `pv → 兴趣 → buy` 的时间方向；本数据证明顺序确实改变结果：仅要求三类行为在期内都出现时有 "
        f"{comma(sens['loose_complete_users'])} 人，加上严格先后后剩 {comma(sens['strict_full_users'])} 人，少 {comma(sens['loose_but_not_strict_users'])} 人（{float(sens['loose_but_not_strict_share_pct']):.2f}%）。",
        "",
        "## 2 · 事件级：仿原文口径，只作对账",
        "",
    ]
    lines += markdown_table(
        ["阶段", "事件条数", "相对上一步", "相对 PV 事件"],
        [
            ["PV 事件", comma(ev["pv_events"]), "基准", pct(100)],
            ["收藏 + 加购事件", comma(ev["interest_events"]), pct(ev["interest_to_pv_event_pct"]), pct(ev["interest_to_pv_event_pct"])],
            ["购买事件", comma(ev["buy_events"]), pct(ev["buy_to_interest_event_pct"]), pct(ev["buy_to_pv_event_pct"])],
        ],
        right={1, 2, 3},
    )
    lines += [
        "",
        f"拆开：`fav = {comma(ev['fav_events'])}`，`cart = {comma(ev['cart_events'])}`，两者合计 `{comma(ev['interest_events'])}`；`buy = {comma(ev['buy_events'])}`。",
        f"对应三个原文式比值：`(fav+cart)/pv = {float(ev['interest_to_pv_event_pct']):.4f}%`，`buy/(fav+cart) = {float(ev['buy_to_interest_event_pct']):.4f}%`，`buy/pv = {float(ev['buy_to_pv_event_pct']):.4f}%`。**它们是事件次数比，不是本报告的漏斗转化率。** 此处若只看比值，会以为 PV→兴趣只留下不到一成；换成用户是否触及过兴趣，结果是八成多，因为一个用户可产生很多 PV 事件。",
        "",
        "## 3 · 用户级宽松漏斗（主口径，不要求顺序）",
        "",
        "严格嵌套定义：S1 = 期内至少一次 PV；S2 = S1 中至少一次 fav 或 cart；S3 = S2 中至少一次 buy。S3 ⊆ S2 ⊆ S1；但 S3 只要求“期内出现过”，**不保证购买发生在兴趣之后**。",
        "",
    ]
    lines += markdown_table(
        ["阶段", "用户定义", "人数", "相对上一步", "相对 PV 用户"],
        [
            ["S1", "有一次及以上 PV", comma(pv_users), "基准", pct(100)],
            ["S2", "S1 且期内有 fav 或 cart", comma(loose_s2), pct(loose["interest_rate_from_pv_pct"]), pct(loose["interest_rate_from_pv_pct"])],
            ["S3", "S2 且期内有 buy", comma(loose_s3), pct(loose["buy_rate_given_pv_and_interest_pct"]), pct(loose["overall_conversion_pct"])],
        ],
        right={2, 3, 4},
    )
    lines += [
        "",
        f"- S1→S2 减少 **{comma(loose_loss_1)}** 人（条件降幅 {100.0 - float(loose['interest_rate_from_pv_pct']):.2f}%）；S2→S3 减少 **{comma(loose_loss_2)}** 人（条件降幅 {100.0 - float(loose['buy_rate_given_pv_and_interest_pct']):.2f}%）。无论绝对人数还是相对降幅，**最大缺口都在 S2→S3，即有兴趣但期内未见购买**。这不是说“收藏导致不买”或“运营造成了流失”，只是关联描述。",
        f"- **不能把 60.9974% 误写成所有 PV 用户的购买率。** 主漏斗的终点 S3 排除了没有收藏/加购的购买用户；若只问“PV 用户中任意时间有购买的占比”，答案是 **{comma(loose['pv_any_buy_users'])} / {comma(pv_users)} = {float(loose['any_buy_rate_from_pv_pct']):.4f}%**。两个数回答不同的问题，报告都要保留。",
        "",
        "| 漏斗外或非嵌套终点的人群 | 人数 | 占谁 |",
        "| --- | ---: | --- |",
        f"| PV 且有购买（不要求先兴趣） | {comma(loose['pv_any_buy_users'])} | 占 {comma(pv_users)} 名 PV 用户 {float(loose['any_buy_rate_from_pv_pct']):.2f}% |",
        f"| 其中有 PV、有 buy、但全期无 fav/cart | {comma(loose['pv_direct_buy_users'])} | 占 PV 购买用户 {float(loose['direct_buy_share_of_pv_buyers_pct']):.2f}%；不进入主嵌套终点 |",
        f"| PV 且有 fav/cart，但期内无 buy | {comma(loose['pv_interest_no_buy_users'])} | S2→S3 未观察到购买者 |",
        f"| 没有任何 fav/cart 的 PV 用户 | {comma(loose['pv_no_interest_users'])} | 占 PV 用户 {100.0 * int(loose['pv_no_interest_users']) / pv_users:.2f}% |",
        f"| 全期无 PV 的购买用户 | {comma(loose['buyers_without_pv'])} | 占全部 {comma(loose['all_buyer_users'])} 名购买用户 {direct_share_all_buyers:.2f}%；从 PV 起算的漏斗看不到 |",
        "",
        "## 4 · 严格时序漏斗（全观察窗）",
        "",
        "口径：对同一用户，存在一笔 PV、一笔收藏或加购、一笔购买，满足 `pv.dt < fav_or_cart.dt < buy.dt`。相邻步骤必须在**严格更晚的秒**；同一秒的 PV 与兴趣、或兴趣与购买不计为先后。允许三步之间有其他行为。实现上：取每人最早 PV；取严格晚于它的最早兴趣；取严格晚于该兴趣的最早购买。三者同时存在即完成。",
        "",
    ]
    lines += markdown_table(
        ["严格阶段", "人数", "相对上一步转化", "相对上一步流失", "较上一阶段少的人数", "相对 PV 用户"],
        [
            ["有过 PV", comma(full["stage1_pv_users"]), "基准", "—", "—", pct(100)],
            ["之后有收藏/加购", comma(full["stage2_pv_then_interest_users"]), pct(full["step1_conversion_pct"]), pct(full["step1_drop_pct"]), comma(full["lost_pv_to_interest_users"]), pct(full["step1_conversion_pct"])],
            ["之后再购买", comma(full["stage3_pv_then_interest_then_buy_users"]), pct(full["step2_conversion_pct"]), pct(full["step2_drop_pct"]), comma(full["lost_interest_to_buy_users"]), pct(full["overall_conversion_pct"])],
        ],
        right={1, 2, 3, 4, 5},
    )
    lines += [
        "",
        f"**严格全期整体转化 {float(full['overall_conversion_pct']):.4f}%**（{comma(full['stage3_pv_then_interest_then_buy_users'])} / {comma(full['stage1_pv_users'])}）。两阶段条件流失为 {float(full['step1_drop_pct']):.2f}% 和 {float(full['step2_drop_pct']):.2f}%；**最大仍在兴趣→购买**，较上一阶段少 {comma(full['lost_interest_to_buy_users'])} 人，多于第一阶段的 {comma(full['lost_pv_to_interest_users'])} 人。",
        "",
        "**为什么严格结果比主口径小？** 宽松 S3 有 "
        f"{comma(loose_s3)} 人，严格全期完成 {comma(sens['strict_full_users'])} 人。差额 {comma(sens['loose_but_not_strict_users'])} 人（占宽松完成者 {float(sens['loose_but_not_strict_share_pct']):.2f}%）虽在期内三类行为都出现过，却不存在一条严格递增路径。拆分：{comma(sens['no_interest_strictly_after_first_pv_users'])} 人没有任何严格晚于首次 PV 的收藏/加购（兴趣都在首次 PV 之前或同一秒）；其余 {comma(sens['no_buy_strictly_after_eligible_interest_users'])} 人虽有兴趣在 PV 之后，但没有严格晚于该兴趣的购买（购买更早或同一秒）。因此“宽松漏斗”只回答是否触及，“严格漏斗”回答是否完成有序路径，两者不能互相替代。",
        "",
        "## 5 · 24 小时窗口敏感性",
        "",
        "**窗口假设**：以用户在数据中第一次观测到的 PV 为起点 `t0`；必须有兴趣时间 `t_interest` 满足 `t0 < t_interest ≤ t0+24h`；必须有购买时间 `t_buy` 满足 `t_interest < t_buy ≤ t0+24h`。购买在24小时终点整点（差恰好86400秒）算在内；同一秒仍不算先后。起点固定为观察期内首次 PV，不是滚动任意 PV。",
        "",
    ]
    lines += markdown_table(
        ["24h 严格阶段", "人数", "相对上一步转化", "相对上一步流失", "较上一阶段少的人数", "相对 PV 用户"],
        [
            ["有过 PV（起算人群）", comma(short["stage1_pv_users"]), "基准", "—", "—", pct(100)],
            ["首次 PV 后 24h 内有收藏/加购", comma(short["stage2_pv_then_interest_within24h_users"]), pct(short["step1_conversion_pct"]), pct(short["step1_drop_pct"]), comma(short["lost_pv_to_interest_users"]), pct(short["step1_conversion_pct"])],
            ["兴趣后且不晚于 24h 完成购买", comma(short["stage3_pv_then_interest_then_buy_within24h_users"]), pct(short["step2_conversion_pct"]), pct(short["step2_drop_pct"]), comma(short["lost_interest_to_buy_users"]), pct(short["overall_conversion_pct"])],
        ],
        right={1, 2, 3, 4, 5},
    )
    lines += [
        "",
        f"**24h 严格整体转化 {float(short['overall_conversion_pct']):.4f}%**，低于全 9 天的 {float(full['overall_conversion_pct']):.4f}%。全 9 天严格完成者中，有 **{comma(sens['strict_full_but_after_24h_users'])}** 人（{float(sens['strict_after_24h_share_pct']):.2f}%）的购买晚于首次 PV 起 24 小时，或兴趣已越过 24h 截止线，因而不再计入 24h 严格完成。**窗口不是装饰：同一批用户、同样要求顺序，换成 24h 后整体转化从五成多降到不足一成。报告任何“转化率”都必须同时写清起止时间、起点和顺序。**",
        "",
        "**边界与偏见**：首次观测 PV 未必是真实首次访问（数据左截断；且只看 9 天）；固定首次 PV 作为起点偏保守，可能把后续新会话中的转化排除在 24h 口径之外。若业务采用“任意一次 PV 的 24 小时滚动归因”，数值会不同；本报告没有把那种口径与首次 PV 口径混用，也不把 24h 数值称为永久流失率。",
        "",
        "## 6 · 图与复现",
        "",
        "![四种口径的转化漏斗](../figures/02_funnel.png)",
        "",
        "*图 02 · A 事件级仅供对账；B 用户级宽松主口径；C/D 为严格时序的全 9 天与首次 PV 后 24h。每个子图使用自己的量纲和各自起点为基准，不能跨子图直接用柱高比较。*",
        "",
        "```powershell",
        r".\.venv\Scripts\python.exe src\make_figures.py   # 生成 figures\02_funnel.png（也重生成其他图）",
        r".\.venv\Scripts\python.exe src\funnel_report.py  # 重跑阶段 4 SQL、结果表与本报告",
        "```",
        "",
        "验收答案：主口径最大流失在**兴趣→购买**这一步（条件降幅 "
        f"{100.0 - float(loose['buy_rate_given_pv_and_interest_pct']):.2f}%，较上一阶段少 {comma(loose_loss_2)} 人）；严格全期也在这里最大。该结论是观察到的未完成比例，不是因果效应，且必须连同“不要求顺序”的主口径与“24h 敏感性”一起汇报。",
        "",
    ]

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {args.report}", flush=True)
    print("HEADLINE", {
        "loose": [pv_users, loose_s2, loose_s3], "strict_full": int(full["stage3_pv_then_interest_then_buy_users"]),
        "strict_24h": int(short["stage3_pv_then_interest_then_buy_within24h_users"]),
        "largest_drop_step": "S2->S3",
    }, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
