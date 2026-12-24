"""Run Stage 7 RF scoring SQL, save audit tables, and write reports/07_rf_segments.md."""

from __future__ import annotations

import argparse
import csv
from collections import OrderedDict
from pathlib import Path

import duckdb

from profile_data import comma, markdown_table, text
from sql_runner import load_named_queries, run_query


ROOT = Path(__file__).resolve().parents[1]
SEGMENT_ORDER = ["high_r_high_f", "low_r_high_f", "high_r_low_f", "low_r_low_f"]


def rows_as_dicts(results, name: str) -> list[dict]:
    columns, rows = results[name]
    return [dict(zip(columns, row)) for row in rows]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "clean" / "ub.duckdb")
    parser.add_argument("--sql", type=Path, default=ROOT / "sql" / "07_rf.sql")
    parser.add_argument("--report", type=Path, default=ROOT / "reports" / "07_rf_segments.md")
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
        with (args.tables / f"07_{name}.csv").open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            writer.writerows(rows)
        print(f"{name}: {len(rows)} row(s)", flush=True)
    conn.close()

    overview = rows_as_dicts(results, "rf_scope_overview")[0]
    thresholds = rows_as_dicts(results, "rf_thresholds")[0]
    r_dist = rows_as_dicts(results, "rf_r_score_distribution")
    f_dist = rows_as_dicts(results, "rf_f_score_distribution")
    matrix = rows_as_dicts(results, "rf_score_matrix")
    r_days = rows_as_dicts(results, "rf_r_days_distribution")
    f_head = rows_as_dicts(results, "rf_f_frequency_head")
    segments = rows_as_dicts(results, "rf_segment_summary")
    check = rows_as_dicts(results, "rf_score_reconciliation")[0]

    buyers = int(overview["scored_buyers"])
    excluded = int(overview["excluded_nonbuyers"])
    total_active = buyers + excluded
    total_buys = int(overview["total_buy_events"])
    total_buyer_pv = int(overview["total_pv_events_of_buyers"])
    assert buyers == 672404 and excluded == 315587 and total_active == 987991
    assert int(overview["min_r_days"]) == 1 and int(overview["max_r_days"]) == 9
    assert abs(float(overview["mean_r_days"]) - 3.558) < 0.001
    assert int(overview["min_f"]) == 1 and int(overview["max_f"]) == 262
    assert abs(float(overview["mean_f"]) - 2.998) < 0.001 and float(overview["median_f"]) == 2.0
    assert total_buys == 2015807 and int(overview["scored_buyers_with_zero_pv"]) == 3094
    assert total_buyer_pv == 66797435 and abs(float(overview["mean_pv_events_per_scored_buyer"]) - 99.34) < 0.01

    cut_values = [float(thresholds[k]) for k in ("r_days_p20", "r_days_p40", "r_days_p60", "r_days_p80", "f_events_p20", "f_events_p40", "f_events_p60", "f_events_p80")]
    assert cut_values == [1.0, 2.0, 4.0, 6.0, 1.0, 2.0, 3.0, 4.0]
    assert [int(row["r_score"]) for row in r_dist] == [5, 4, 3, 2, 1]
    assert [int(row["f_score"]) for row in f_dist] == [1, 2, 3, 4, 5]
    assert sum(int(row["users"]) for row in r_dist) == buyers
    assert sum(int(row["users"]) for row in f_dist) == buyers
    # Direct score is monotone in the original metric: higher R score = fewer days since purchase; higher F score = more buys.
    r_means = {int(row["r_score"]): float(row["mean_r_days"]) for row in r_dist}
    assert all(r_means[score] > r_means[score + 1] for score in range(1, 5))
    f_means = {int(row["f_score"]): float(row["mean_f"]) for row in f_dist}
    assert all(f_means[score] < f_means[score + 1] for score in range(1, 5))
    assert r_means[1] > 7 and r_means[5] == 1.0
    assert abs(float(f_dist[-1]["max_f"]) - 262.0) < 0.001
    assert sum(int(row["buy_events"]) for row in f_dist) == total_buys

    assert len(matrix) == 25 and sum(int(row["users"]) for row in matrix) == buyers
    matrix_by_key = {(int(row["r_score"]), int(row["f_score"])): int(row["users"]) for row in matrix}
    for row in r_dist:
        score = int(row["r_score"])
        assert sum(matrix_by_key[(score, f_score)] for f_score in range(1, 6)) == int(row["users"])
    for row in f_dist:
        score = int(row["f_score"])
        assert sum(matrix_by_key[(r_score, score)] for r_score in range(1, 6)) == int(row["users"])

    assert len(segments) == 4
    assert [row["segment_code"] for row in segments] == SEGMENT_ORDER
    assert [row["segment_name"] for row in segments] == ["重要价值客户", "重要保持客户", "一般发展客户", "一般挽留客户"]
    assert sum(int(row["users"]) for row in segments) == buyers
    assert sum(int(row["buy_events"]) for row in segments) == total_buys
    assert sum(int(row["pv_events"]) for row in segments) == total_buyer_pv
    assert int(check["metric_users"]) == int(check["scored_users"]) == int(check["segmented_users"]) == buyers
    assert int(check["invalid_scores"]) == 0
    assert int(check["metric_buy_events"]) == int(check["segmented_buy_events"]) == int(check["buy_rows_in_ub"]) == total_buys
    assert int(check["distinct_buyers_in_ub"]) == buyers
    assert int(check["high_r_users"]) == sum(int(row["users"]) for row in r_dist if int(row["r_score"]) >= 4)
    assert int(check["high_f_users"]) == sum(int(row["users"]) for row in f_dist if int(row["f_score"]) >= 4)
    assert int(check["high_r_high_f_users"]) == int(segments[0]["users"])
    for row in segments:
        users = int(row["users"])
        assert abs(float(row["user_share_pct"]) - 100.0 * users / buyers) < 0.0001
        assert abs(float(row["buy_event_share_pct"]) - 100.0 * int(row["buy_events"]) / total_buys) < 0.0001
        assert abs(float(row["pv_event_share_pct"]) - 100.0 * int(row["pv_events"]) / total_buyer_pv) < 0.0001
        assert abs(float(row["mean_pv_events"]) - int(row["pv_events"]) / users) < 0.011

    by_code = {row["segment_code"]: row for row in segments}
    value, keep, develop, general = (by_code[code] for code in SEGMENT_ORDER)
    high_f_users_share = float(value["user_share_pct"]) + float(keep["user_share_pct"])
    high_f_buy_share = float(value["buy_event_share_pct"]) + float(keep["buy_event_share_pct"])
    value_leverage = float(value["buy_event_share_pct"]) / float(value["user_share_pct"])
    excluded_share = 100.0 * excluded / total_active
    lines: list[str] = []
    lines += ["# 07 · RF 用户分层：只有 R 与 F，没有 M", ""]
    lines += [
        "> 数据：清洗后的 `ub`（100,095,182 行，去重、北京时间 9 日窗口、四类合法行为）；**快照日固定为 2017-12-04**。",
        "> SQL：`sql/07_rf.sql`；原始结果表在 `reports/tables/07_*.csv`。运行 `python src/make_figures.py` 生成 [RF 分层图](../figures/04_rfm_segments.png)，运行 `python src/rf_report.py` 重跑本报告。",
        "",
        "## 口径与范围",
        "",
        f"- **范围**：期内至少有一次 `buy` 的 **{comma(buyers)}** 名购买用户进入 RF 评分；从未购买的 **{comma(excluded)}** 名活跃用户（占全部 {comma(total_active)} 名活跃用户 {excluded_share:.2f}%）没有最近购买日，不能被当成 R/F 低分人群，另行留给拉新/首购转化分析。",
        "- **R（Recency）**：`DATE '2017-12-04' − 最近一次 buy 的北京时间购买日期`，单位自然日；值越小越近。R=1 表示最近购买日在 12-03，R=9 表示最近购买日在 11-25。快照固定，不用“今天”或不稳定运行日。",
        "- **F（Frequency）**：期内 `buy` 事件记录条数（清洗去重后的购买行数）。它是购买次数，不是购买天数、订单数或件数；数据无订单号/支付流水，同秒多笔无法确认是否同一订单。",
        "- **没有 M**：原始五列只有 user_id、item_id、category_id、behavior_type、ts，没有价格、折扣、实付、退款或利润；因此只做 **RF 分层**，不构造“平均客单价×次数”等假金额。报告中的“价值/保持/发展/挽留”是经营标签，不代表已证明的营收价值。",
        "",
        "## 结论摘要",
        "",
        f"- **两类人群不重叠也不穷尽所有业务问题**：给 {comma(buyers)} 名购买用户做了 RF；另有 {comma(excluded)} 名活跃用户从未购买，不在四象限中。",
        f"- **四象限中人数最多的是“一般挽留客户”**：{comma(general['users'])} 人，占购买用户 **{float(general['user_share_pct']):.2f}%**；但他们仍贡献 **{float(general['buy_event_share_pct']):.2f}%** 的购买次数，不能简单称为“无价值”或放弃。",
        f"- **“重要价值客户”人数占比 {float(value['user_share_pct']):.2f}%，贡献购买次数 {float(value['buy_event_share_pct']):.2f}%**（约为人数占比的 {value_leverage:.2f} 倍）。人均购买 **{float(value['mean_f']):.2f} 次**、平均 PV **{float(value['mean_pv_events']):.2f} 次**、平均最近购买距快照 **{float(value['mean_r_days']):.2f} 天**。",
        f"- **高 F 的两个群（重要价值+重要保持）合计 {high_f_users_share:.2f}% 的购买用户，贡献 {high_f_buy_share:.2f}% 的购买次数。**"
        f"其中“重要保持客户”{comma(keep['users'])} 人（{float(keep['user_share_pct']):.2f}%）平均购买 {float(keep['mean_f']):.2f} 次、平均 PV {float(keep['mean_pv_events']):.2f} 次（四群最高），但平均最近购买距快照 {float(keep['mean_r_days']):.2f} 天，比价值群更久未购买，是值得优先做召回试验的历史高频人群。",
        f"- **“一般发展客户”{comma(develop['users'])} 人（{float(develop['user_share_pct']):.2f}%）**平均 R 仅 **{float(develop['mean_r_days']):.2f} 天**（近期仍在买）、但人均购买 **{float(develop['mean_f']):.2f} 次**，是提升第二/第三次购买的候选；他们只贡献 {float(develop['buy_event_share_pct']):.2f}% 的购买次数。",
        "",
        "## 1 · R、F 的实测分布",
        "",
    ]
    lines += markdown_table(
        ["整体指标（仅购买用户）", "实测值"],
        [
            ["纳入 RF 的购买用户数", comma(buyers)],
            ["被排除的非购买活跃用户数", comma(excluded)],
            ["R 范围 / 均值（天）", f"{overview['min_r_days']}～{overview['max_r_days']} / {float(overview['mean_r_days']):.3f}"],
            ["F 范围 / 均值 / 中位数（次）", f"{overview['min_f']}～{overview['max_f']} / {float(overview['mean_f']):.3f} / {float(overview['median_f']):.0f}"],
            ["购买用户总购买事件数", comma(total_buys)],
            ["购买用户总 PV 事件数", comma(total_buyer_pv)],
            ["购买用户平均 PV 事件数", f"{float(overview['mean_pv_events_per_scored_buyer']):.2f}"],
            ["有购买但全期 PV 为 0 的购买者", comma(overview["scored_buyers_with_zero_pv"])],
        ],
        right={1},
    )
    lines += [
        "",
        "R 只有 1～9 的离散整数天（观察窗只有 9 天），同一天购买的很多人 R 相同；F 是明显的长尾右偏分布：均值 {} 次高于中位数 {} 次，最大 {} 次。对这两类离散/偏态变量，用等宽分组或按均值切分会产生某组极少；本报告用分位阈值直接映射到 1～5 分。".format(float(overview["mean_f"]), int(overview["median_f"]), int(overview["max_f"])),
        "",
        "### R（距快照最近购买天数）原始分布",
        "",
    ]
    lines += markdown_table(
        ["R / 天", "用户数", "占购买用户", "该组平均 F", "该组购买事件数"],
        [[str(row["r_days"]), comma(row["users"]), f"{float(row['user_share_pct']):.2f}%", f"{float(row['mean_f']):.2f}", comma(row["buy_events"])] for row in r_days],
        right={1, 2, 3, 4},
    )
    lines += [
        "",
        "F 的频数（前 15 个取值；完整分布可由 `sql/07_rf.sql` 的 `rf_metrics` 聚合结果重算，本表前 15 行保存在 `reports/tables/07_rf_f_frequency_head.csv`）：",
        "",
    ]
    lines += markdown_table(
        ["F / 次", "用户数", "占购买用户", "该组购买事件数"],
        [[str(row["f_value"]), comma(row["users"]), f"{float(row['user_share_pct']):.2f}%", comma(row["buy_events"])] for row in f_head],
        right={1, 2, 3},
    )
    lines += ["", "> 注：F 的取值很大时单用户占比极小；R 与 F 都有大量并列值，这直接影响下面的打分。", "", "## 2 · 直接分位打分（1～5 分）", ""]
    lines += [
        "使用 DuckDB `quantile_cont(metric, p)` 直接对每个用户（不是对排名）取 20/40/60/80% 连续分位阈值：",
        "",
    ]
    lines += markdown_table(
        ["分位", "R 天数阈值（越小越好）", "F 购买次数阈值（越大越好）"],
        [
            ["p20", f"{float(thresholds['r_days_p20']):g}", f"{float(thresholds['f_events_p20']):g}"],
            ["p40", f"{float(thresholds['r_days_p40']):g}", f"{float(thresholds['f_events_p40']):g}"],
            ["p60", f"{float(thresholds['r_days_p60']):g}", f"{float(thresholds['f_events_p60']):g}"],
            ["p80", f"{float(thresholds['r_days_p80']):g}", f"{float(thresholds['f_events_p80']):g}"],
        ],
        right={1, 2},
    )
    lines += [
        "",
        "**R 评分规则**：`R ≤ p20` 得 5 分；`p20 < R ≤ p40` 得 4 分；`p40 < R ≤ p60` 得 3 分；`p60 < R ≤ p80` 得 2 分；`R > p80` 得 1 分。**F 评分规则**：`F > p80` 得 5 分；`p60 < F ≤ p80` 得 4 分；`p40 < F ≤ p60` 得 3 分；`p20 < F ≤ p40` 得 2 分；`F ≤ p20` 得 1 分。阈值是用户级 R/F 的分位数，不存在“先 `dense_rank` 得到排名，再对排名 `ntile`”的二次排名。",
        "",
        "### R 评分分布",
        "",
    ]
    lines += markdown_table(
        ["R 评分（5=最近）", "用户数", "占比", "实际 R 范围（天）", "组内平均 R（天）"],
        [[str(row["r_score"]), comma(row["users"]), f"{float(row['user_share_pct']):.2f}%", f"{row['min_r_days']}～{row['max_r_days']}", f"{float(row['mean_r_days']):.2f}"] for row in r_dist],
        right={1, 2, 4},
    )
    lines += ["", "### F 评分分布", ""]
    lines += markdown_table(
        ["F 评分（5=最频繁）", "用户数", "占比", "实际 F 范围（次）", "组内平均 F", "组内购买事件数", "占全部购买次数"],
        [[str(row["f_score"]), comma(row["users"]), f"{float(row['user_share_pct']):.2f}%", f"{int(row['min_f']):,}～{int(row['max_f']):,}", f"{float(row['mean_f']):.2f}", comma(row["buy_events"]), f"{100.0 * int(row['buy_events']) / total_buys:.2f}%"] for row in f_dist],
        right={1, 2, 4, 5, 6},
    )
    lines += [
        "",
        "**为什么各分数段人数不等于各 20%？** R 只有 1～9 九个离散值，F 的 1、2、3…各有大量并列。阈值落在并列值上时，本报告让**相同 R/F 的人得相同分**，不人为拆开。因此五分位是“按原始指标直接分位映射”，不是强制等频的五组；这不是双重排名的副作用。若改用 `NTILE(5)`，会恰好每组约 20%，但会把同样 F=1 或同样 R=1 的用户任意分到不同分，解释性更差。",
        "",
        "完整 5×5 评分交叉人数见 `reports/tables/07_rf_score_matrix.csv`；25 个格子均非空，行/列边际与两张分布表逐项对账。",
        "",
        "## 3 · 四象限：高 R × 高 F",
        "",
        "定义：**高 R = R 评分 4～5（更近，实际对应 R≤2 天）**，低 R = R 评分 1～3（R≥3 天）；**高 F = F 评分 4～5（更频繁，实际对应 F≥4 次）**，低 F = F 评分 1～3（F≤3 次）。",
        "",
    ]
    lines += markdown_table(
        ["分群", "R 评分", "F 评分", "经营含义（RF 观察，非金额价值）"],
        [
            ["重要价值客户", "高（4～5）", "高（4～5）", "最近买过、买得频繁；优先维护关系与复购体验"],
            ["重要保持客户", "低（1～3）", "高（4～5）", "历史买得频繁但最近一次相对更久；优先召回/唤回"],
            ["一般发展客户", "高（4～5）", "低（1～3）", "近期仍活跃购买、频次低；培养第二次/第三次购买"],
            ["一般挽留客户", "低（1～3）", "低（1～3）", "最近一次较久、频次低；不宜用高成本统一补贴，先低成本触达/调研"],
        ],
    )
    lines += ["", "### 实测人群画像", ""]
    lines += markdown_table(
        ["分群", "人数", "用户占比", "平均 R（天）", "平均 F（次）", "中位 F", "总购买次数", "贡献购买次数", "平均 PV 事件数"],
        [[row["segment_name"], comma(row["users"]), f"{float(row['user_share_pct']):.2f}%", f"{float(row['mean_r_days']):.2f}", f"{float(row['mean_f']):.2f}", f"{float(row['median_f']):.0f}", comma(row["buy_events"]), f"{float(row['buy_event_share_pct']):.2f}%", f"{float(row['mean_pv_events']):.2f}"] for row in segments],
        right={1, 2, 3, 4, 5, 6, 7, 8},
    )
    lines += [
        "",
        f"**对账**：四群人数合计 {comma(sum(int(row['users']) for row in segments))} = 全部购买用户 {comma(buyers)}；购买次数合计 {comma(sum(int(row['buy_events']) for row in segments))} = 清洗后 buy 行数 {comma(total_buys)}；PV 合计 {comma(sum(int(row['pv_events']) for row in segments))}。平均 PV 是购买用户在期内产生的 pv 事件条数（除以该群用户数），不是独立访客数，也不含非购买用户。",
        "",
        "![RF 用户四象限分层图](../figures/04_rfm_segments.png)",
        "",
        "*图 04 · A：四群人数及对购买次数的贡献；B：四群的组均值位置（横轴平均 R 天数，越小越近；纵轴平均购买次数；气泡面积∝用户数）。B 是**人群均值气泡图**，不是每个用户的散点，也不含金额维度。文件名 `04_rfm_segments.png` 沿用清单，内容为 RF，无 M。*",
        "",
        "### 如何读四群",
        "",
        f"- **重要价值客户**：{comma(value['users'])} 人、占购买用户 {float(value['user_share_pct']):.2f}%，却贡献 {float(value['buy_event_share_pct']):.2f}% 的购买事件（人数占比的 {value_leverage:.2f} 倍）；平均 F {float(value['mean_f']):.2f}、平均 PV {float(value['mean_pv_events']):.2f}。他们近期活跃且高频，但数据没有毛利/客单，不能推断利润最高。",
        f"- **重要保持客户**：{comma(keep['users'])} 人、{float(keep['user_share_pct']):.2f}%，贡献 {float(keep['buy_event_share_pct']):.2f}% 购买事件；平均 F {float(keep['mean_f']):.2f}、平均 PV {float(keep['mean_pv_events']):.2f}（四群最高），但平均 R {float(keep['mean_r_days']):.2f} 天比价值群 {float(value['mean_r_days']):.2f} 天长。这里的“久”只是在 9 天内相对较久，不是长期流失。",
        f"- **一般发展客户**：{comma(develop['users'])} 人、{float(develop['user_share_pct']):.2f}%，平均 R 只 {float(develop['mean_r_days']):.2f} 天（较近），但平均 F 仅 {float(develop['mean_f']):.2f}、中位 F {float(develop['median_f']):.0f}；购买次数贡献 {float(develop['buy_event_share_pct']):.2f}%，低于人数占比。",
        f"- **一般挽留客户**：{comma(general['users'])} 人、{float(general['user_share_pct']):.2f}%，平均 R {float(general['mean_r_days']):.2f} 天、平均 F {float(general['mean_f']):.2f}、平均 PV {float(general['mean_pv_events']):.2f}；虽是人数最大群，仍贡献 {float(general['buy_event_share_pct']):.2f}% 的购买事件，不能一刀切放弃。",
        "",
        "## 4 · 可落地的运营建议（按 RF，不含金额）",
        "",
        f"1. **重要价值客户：做留存与复购体验，而不是无差别打折。** 该群 {float(value['user_share_pct']):.2f}% 的用户贡献 {float(value['buy_event_share_pct']):.2f}% 的购买事件。可优先提供会员权益、个性化补货提醒、优先客服与新品尝鲜；每次活动设对照组看增量购买次数/天，且因为缺少金额字段，不能算 ROI、利润提升或优惠券最优面额。",
        f"2. **重要保持客户：优先验证“唤回”是否真能带来增量。** 该群平均 F {float(keep['mean_f']):.2f}、PV {float(keep['mean_pv_events']):.2f} 都较高，但最近购买更早（平均 R {float(keep['mean_r_days']):.2f} 天）。可测试针对近期未回购的个性化推荐/限时权益，以随机对照和真实订单数据评估提升；在此之前只写“召回候选”，不要断言他们已流失或召回一定有效。",
        f"3. **一般发展客户：用低成本引导第二次购买；一般挽留客户：先低干扰运营与调研。** 发展群 {float(develop['user_share_pct']):.2f}% 的购买用户近期活跃（平均 R {float(develop['mean_r_days']):.2f} 天）但平均只买 {float(develop['mean_f']):.2f} 次，可测试首购或低频后的使用引导、组合/补充装推荐与第二单激励；挽留群占 {float(general['user_share_pct']):.2f}% 且贡献 {float(general['buy_event_share_pct']):.2f}% 购买次数，预算有限时先做自动化提醒/内容触达与反馈收集，避免高成本统一补贴。",
        "",
        "**边界**：R/F 是期内行为描述，分层不是因果结论；标签“价值/保持/发展/挽留”是标准命名习惯，不表示已测得客户终身价值。快照日固定；换快照或延长观察窗，分数与人群会变。F 是经过全五列去重后的购买行数，同日同秒多笔无法核验为多个独立订单。缺少 M，任何营收、毛利、客单价、ROI 或优惠成本结论都不在本报告能力范围内。",
        "",
        "## 5 · 复现",
        "",
        "```powershell",
        r".\.venv\Scripts\python.exe src\make_figures.py  # 生成 figures\04_rfm_segments.png（也重生成其他图）",
        r".\.venv\Scripts\python.exe src\rf_report.py      # 重跑阶段 7 RF SQL、结果表与本报告",
        "```",
        "",
    ]

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {args.report}", flush=True)
    print("HEADLINE", {
        "buyers": buyers, "segments": {row["segment_name"]: [int(row["users"]), row["user_share_pct"], row["buy_event_share_pct"], row["mean_f"], row["mean_pv_events"]] for row in segments},
        "mean_r": overview["mean_r_days"], "mean_f": overview["mean_f"],
    }, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
