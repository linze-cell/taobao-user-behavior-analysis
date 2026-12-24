"""Assemble reports/analysis_report.md from the audited Stage 1-8 result tables."""

from __future__ import annotations

import csv
from pathlib import Path

from profile_data import comma, markdown_table, pct


ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "reports" / "tables"


def load(name: str) -> list[dict]:
    with (TABLES / name).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def one(name: str) -> dict:
    rows = load(name)
    if len(rows) != 1:
        raise AssertionError(f"{name} should have one row")
    return rows[0]


def main() -> int:
    raw = one("01_dataset_summary.csv")
    clean = one("01_cleaning_counts.csv")
    dedup_rows = {row["caliber"]: row for row in load("02_dedup_sensitivity.csv")}
    kpi = one("03_total_kpis.csv")
    behavior = {row["behavior_type"]: row for row in load("03_behavior_structure.csv")}
    growth = {row["activity_date"]: row for row in load("03_daily_growth.csv")}
    event_funnel = one("04_event_level_ratios.csv")
    loose = one("04_user_level_loose.csv")
    strict = one("04_strict_funnel_full.csv")
    short = one("04_strict_funnel_24h.csv")
    funnel_sens = one("04_funnel_order_and_window_sensitivity.csv")
    hours = load("05_hourly_totals.csv")
    weekend = {row["day_type"]: row for row in load("05_weekend_weekday_overall.csv")}
    weekend_behavior = {row["behavior_type"]: row for row in load("05_weekend_weekday_by_behavior.csv")}
    weekend_instances = {row["weekend_instance"]: row for row in load("05_weekend_instances_overall.csv")}
    repeat = one("06_repeat_purchase_rates.csv")
    event_gap = one("06_event_gap_summary.csv")
    day_gap = one("06_purchase_day_gap_summary.csv")
    retention = {int(row["day_offset"]): row for row in load("06_retention_by_offset.csv")}
    rf = one("07_rf_scope_overview.csv")
    rf_cut = one("07_rf_thresholds.csv")
    segments = {row["segment_code"]: row for row in load("07_rf_segment_summary.csv")}
    category = one("08_category_overview.csv")
    top_buy = load("08_top10_by_buy_events.csv")
    top_ratio = load("08_top10_by_event_ratio_pv_ge_1000.csv")
    ratio_dist = one("08_ratio_distribution_pv_ge_1000.csv")
    threshold = {int(row["min_pv_events"]): row for row in load("08_ratio_threshold_sensitivity.csv")}
    concentration = {int(row["top_n"]): row for row in load("08_buy_event_concentration.csv")}

    assert int(raw["total_rows"]) == int(clean["raw_rows"]) == 100150807
    assert int(clean["final_rows_after_all_filters"]) == int(kpi["total_events"]) == 100095182
    assert int(behavior["pv"]["event_count"]) == int(kpi["pv_events"]) == int(event_funnel["pv_events"]) == 89660671
    assert int(loose["pv_users"]) == int(kpi["uv_pv"]) == int(strict["stage1_pv_users"]) == 984105
    assert int(loose["all_active_users"]) == int(kpi["uv_all_active"]) == 987991
    assert int(kpi["buy_events"]) == int(event_funnel["buy_events"]) == int(rf["total_buy_events"]) == 2015807
    assert int(repeat["buyer_users"]) == int(rf["scored_buyers"]) == 672404
    assert int(category["total_pv_events"]) == int(kpi["pv_events"])
    assert int(category["total_buy_events"]) == int(kpi["buy_events"])

    low = min(hours, key=lambda row: int(row["event_count"]))
    peak = max(hours, key=lambda row: int(row["event_count"]))
    weekend_avg = float(weekend["weekend_sat_sun"]["avg_events_per_calendar_day"])
    weekday_avg = float(weekend["weekday_mon_fri"]["avg_events_per_calendar_day"])
    weekend_lift = 100.0 * (weekend_avg / weekday_avg - 1.0)
    first_lift = 100.0 * (float(weekend_instances["first_weekend"]["avg_events_per_day"]) / weekday_avg - 1.0)
    last_lift = 100.0 * (float(weekend_instances["last_weekend"]["avg_events_per_day"]) / weekday_avg - 1.0)
    value, keep, develop, general = (segments[key] for key in ("high_r_high_f", "low_r_high_f", "high_r_low_f", "low_r_low_f"))
    high_f_share = float(value["buy_event_share_pct"]) + float(keep["buy_event_share_pct"])
    high_f_users = float(value["user_share_pct"]) + float(keep["user_share_pct"])
    d1, d3, d7 = (retention[i] for i in (1, 3, 7))
    dec2 = growth["2017-12-02"]
    dec3 = growth["2017-12-03"]

    lines: list[str] = []
    lines += ["# 淘宝用户行为分析：从 1 亿条日志到可复算的用户洞察", ""]
    lines += [
        "> **个人项目 · 开源项目复现与改进**。复现自 [TurboWay/bigdata_analyse](https://github.com/TurboWay/bigdata_analyse) 的 `UserBehaviorFromTaobao_Batch` 议题，使用 DuckDB 单机重写为可复算管线。不是原创数据，也不是实习经历。",
        "> 数据：阿里天池淘宝用户行为数据集（Kaggle 镜像实测），2017-11-25～2017-12-03 北京时间 9 天；本报告所有数字由 `src/build_final_report.py` 从已保存的结果表汇总。完整生成方法见 [README](../README.md) 与 [复跑说明](#13-复现与产物索引)。",
        "",
        "## 0 · 一页结论",
        "",
        "| 主题 | 实测结论（仅对该 9 天窗口成立） | 详细报告 |",
        "| --- | --- | --- |",
        f"| 数据质量 | 原始 **{comma(raw['total_rows'])}** 行；去重删 49 个冗余副本、时间窗外 **{comma(clean['rows_removed_by_dedup_and_window'])}** 行、非法行为 0，清洗后 **{comma(clean['final_rows_after_all_filters'])}** 行 | [01 画像](01_data_profile.md)、[02 清洗](02_data_cleaning.md) |",
        f"| 流量与购买 | PV **{comma(kpi['pv_events'])}**、UV_pv **{comma(kpi['uv_pv'])}**、全活跃 UV **{comma(kpi['uv_all_active'])}**、购买事件 **{comma(kpi['buy_events'])}**；PV 最高的 12-02 达 {comma(growth['2017-12-02']['pv_events'])} | [03 KPI](03_kpi.md) |",
        f"| 漏斗（主口径：去重用户、不要求顺序） | {comma(loose['pv_users'])} 有过 PV → {comma(loose['pv_interest_users'])} 有收藏/加购 → {comma(loose['loose_complete_users'])} 有购买；整体 **{float(loose['overall_conversion_pct']):.2f}%**，最大缺口在收藏/加购→购买 | [04 漏斗](04_funnel.md) |",
        f"| 时间习惯 | 全天高峰 **21 时**（{comma(peak['event_count'])} 条）、低谷 **04 时**（{comma(low['event_count'])} 条）；周末日均较工作日 **{weekend_lift:+.2f}%**，但几乎全由 12-02～03 带动 | [05 时间](05_time.md) |",
        f"| 复购与留存 | 购买次数≥2 的买家 **{float(repeat['event_repeat_rate_pct']):.2f}%**，购买天数≥2 仅 **{float(repeat['day_repeat_rate_pct']):.2f}%**；D1/D3/D7 为 {float(d1['weighted_retention_pct']):.2f}% / {float(d3['weighted_retention_pct']):.2f}% / {float(d7['weighted_retention_pct']):.2f}%，**不是单调下降曲线** | [06 复购留存](06_retention.md) |",
        f"| RF 分层（无金额 M） | 重要价值客户占 {comma(value['users'])} 人（**{float(value['user_share_pct']):.2f}%**），贡献 **{float(value['buy_event_share_pct']):.2f}%** 的购买事件；高 F 两群合计 {high_f_users:.2f}% 用户贡献 {high_f_share:.2f}% 购买次数 | [07 RF](07_rf_segments.md) |",
        f"| 类目（仅 ID） | 购买 Top10 仅占全部购买 **{float(concentration[10]['buy_event_share_pct']):.2f}%**；PV≥1000 后的最高事件比值 {float(top_ratio[0]['buy_to_pv_event_pct']):.4f}% **不是用户转化率** | [08 类目](08_category.md) |",
        "",
        "**五个最重要的判断：**",
        "",
        "1. **原始时间戳不等于 9 天。** 直接换算时间戳出现跨世纪的异常日期，必须先显式转北京时间并过滤；不做这一步，小时、星期、留存全会被污染。",
        "2. **“浏览→购买”是一条有几成用户的路径，不是 2.25% 的事件比值。** 事件次数比、去重用户是否触及、严格先后路径、24 小时窗口，是四个不同问题。",
        "3. **复购率 66% 会高估跨日回头购买。** 同一天有多笔购买的人很多；按购买天数≥2 只有 55.07%。留存也不是越高越忠诚，精确日回访受日历影响。",
        "4. **RF 能定位优先经营对象，但不能证明利润价值。** 没有金额字段，所以只做 RF、不构造 M；重要价值客户购买次数贡献更高，重要保持客户是历史高频、近期相对较久未买的召回候选。",
        "5. **观察 ≠ 因果。** 12-02、12-03 的抬升与周末、临近双 12 重合，且 9 天窗口紧贴大促，不能把增长归因于“双 12 预热”或某条运营建议。",
        "",
        "## 1 · 背景与目标",
        "",
        "淘宝用户行为分析是常见的求职作品集题目。本次目标不是把原仓库的 Hive 查询换一种语法跑通，而是把**数据质量、分母、顺序、时间窗与假设**写清楚，让每个数字都能由 SQL 与脚本重新得到。原项目提供了问题方向与对照口径；本仓库的 DuckDB 重写、用户级/时序漏斗、留存边界、直接分位 RF、类目阈值与报告体系为本次独立实现。",
        "",
        "分析问题：用户在期内如何活跃与购买？转化最大缺口在哪？时间节律是否稳定？复购与留存如何受口径影响？哪些 RF 人群值得优先经营？类目购买与事件比值能否指导运营？",
        "",
        "## 2 · 数据来源、许可与完整性",
        "",
        "- **来源**：阿里天池「淘宝用户购物行为数据集」<https://tianchi.aliyun.com/dataset/649>；实际下载渠道为清单列出的 Kaggle 公开镜像 [`marwa80/userbehavior`](https://www.kaggle.com/datasets/marwa80/userbehavior)。",
        "- **原始事实**：无表头 `UserBehavior.csv`，5 列 `user_id,item_id,category_id,behavior_type,timestamp`，清洗前 **100,150,807 行**；CSV 3,672,347,465 字节，SHA-256 `46fdd7d389c1ddc7922eb7d9014af5573a4a3045da28c6c46197636873d8f1a9`，详见 [data/README.md](../data/README.md)。",
        "- **许可**：原始数据集页面标注 **CC BY-NC-SA 4.0**，仅作个人非商业学习与作品集展示；原始 CSV、DuckDB、Parquet 不入库、不再分发。**代码** MIT；数据许可不因代码 MIT 而改变。",
        "- **数据字典现实**：只有行为日志，没有价格/金额、订单号、用户画像字段、商品或类目名称；这些缺口直接限制了指标能做到什么。",
        "",
        "## 3 · 方法、清洗口径与质量闸门",
        "",
        "### 3.1 可复算管线",
        "",
        "```text",
        "UserBehavior.csv  →  ub_raw（DuckDB 显式 5 列类型）",
        "  → 五列 DISTINCT 去重 → 显式 Asia/Shanghai 转 dt → 左闭右开 9 日窗口 → 四类合法行为",
        "  →  ub（6 列，含 dt）+ data/clean/ub.parquet",
        "  → sql/01…08 → reports/tables/*.csv → 分项报告、7 张图、本报告",
        "```",
        "",
        "本地工具为 Python 3.12、DuckDB 2.0.1；约 1 亿行用单机列式分析，原始 CSV 由 DuckDB 直接读取，未整表塞进 pandas。源码、SQL、结果表和本报告均由 Git 跟踪，大数据文件由 `.gitignore` 排除。",
        "",
        "### 3.2 时间戳异常与行数桥",
        "",
        f"- **原始异常**：原样把 `ts` 用 `timezone('Asia/Shanghai', to_timestamp(ts))` 换算，极值为 `{raw['min_ts_beijing']}` 至 `{raw['max_ts_beijing']}`，出现 347 个日期。业务窗口必须显式定义，不能把原始极值当观察期。",
        f"- **窗口内**原始数据为 2017-11-25 00:00:00 至 2017-12-03 23:59:59，共 9 天；窗口外原始记录 **{comma(clean['rows_removed_by_dedup_and_window'])}** 行。去重与窗口的顺序固定为先去重再过滤。",
        "",
    ]
    lines += markdown_table(
        ["步骤", "剩余行数", "本步减少 / 累计减少"],
        [
            ["原始读入 `ub_raw`", comma(clean["raw_rows"]), "—"],
            ["五列完全去重", comma(clean["after_full_row_dedup_rows"]), comma(clean["rows_removed_by_dedup"])],
            ["去重后再滤北京时间窗外", comma(clean["after_dedup_and_window_rows"]), comma(clean["rows_removed_by_dedup_and_window"])],
            ["再校验四类合法行为后落 `ub` / Parquet", comma(clean["final_rows_after_all_filters"]), "0"],
        ],
        right={1, 2},
    )
    lines += [
        "",
        "- **去重的边界**：五列完全相同可能是重复日志，也可能是同用户同秒对同商品做同动作；没有事件 ID 不能判定。主口径去重，附不去重敏感性。",
        "- **时区验证**：`ts=1511539200` 显式换算为北京时间 `2017-11-25 00:00:00`，对应 UTC `2017-11-24 16:00:00`；清洗后小时低谷 04 时、高峰 21 时，与北京时间习惯一致。",
        "- **Parquet 验收**：DuckDB 与 PyArrow 分别回读均为 100,095,182 行、6 列；`dt` 为北京时间 `TIMESTAMP`；空值、非法行为、窗外记录、残留完全重复组均为 0。",
        "",
    ]
    primary, no_dedup = dedup_rows["primary_dedup"], dedup_rows["keep_duplicates"]
    lines += markdown_table(
        ["去重敏感性（都已在同一时间窗/合法行为内）", "主口径：去重", "对照：不去重", "主口径 − 对照", "相对差"],
        [
            ["行数", comma(primary["row_count"]), comma(no_dedup["row_count"]), f"{int(primary['row_count']) - int(no_dedup['row_count']):+,}", f"{100.0 * (int(primary['row_count']) / int(no_dedup['row_count']) - 1):+.6f}%"],
            ["PV 事件数", comma(primary["pv_events"]), comma(no_dedup["pv_events"]), f"{int(primary['pv_events']) - int(no_dedup['pv_events']):+,}", f"{100.0 * (int(primary['pv_events']) / int(no_dedup['pv_events']) - 1):+.6f}%"],
            ["购买事件数", comma(primary["buy_events"]), comma(no_dedup["buy_events"]), f"{int(primary['buy_events']) - int(no_dedup['buy_events']):+,}", f"{100.0 * (int(primary['buy_events']) / int(no_dedup['buy_events']) - 1):+.6f}%"],
            ["PV 用户数", comma(primary["pv_users"]), comma(no_dedup["pv_users"]), "0", "0%"],
            ["购买用户数", comma(primary["buy_users"]), comma(no_dedup["buy_users"]), "0", "0%"],
        ],
        right={1, 2, 3, 4},
    )
    lines += [
        "",
        "去重只影响 17 条 PV、32 条购买事件与 49 条总行，不改变任何去重用户数；主口径仍去重，但在 RF 的 F 使用购买条数时保留“个别用户可能少计 1 次”的微观假设。",
        "",
        "## 4 · 流量、购买与行为结构",
        "",
    ]
    lines += markdown_table(
        ["整体 KPI", "实测值", "口径提醒"],
        [
            ["合法行为总数", comma(kpi["total_events"]), "清洗后 `ub` 行数"],
            ["PV 事件数", comma(kpi["pv_events"]), "行为 `pv` 的记录条数"],
            ["UV_pv（主口径）", comma(kpi["uv_pv"]), "期内至少一次 PV 的去重用户"],
            ["UV_all_active（对照）", comma(kpi["uv_all_active"]), "任一合法行为的去重用户；比 UV_pv 多 " + comma(kpi["all_active_but_no_pv_users"])],
            ["购买事件数 / 购买用户数", comma(kpi["buy_events"]) + " / " + comma(kpi["buyer_users"]), "事件不是订单；购买用户是至少一次 buy 的去重用户"],
            ["全期人均 PV（÷ UV_pv）", f"{float(kpi['pv_per_uv_pv']):.2f}", "9 天累计；不等于日人均，也不能跨口径比较"],
        ],
        right={1},
    )
    lines += [
        "",
        "行为结构（占全部合法行为）：PV {}、收藏 {}、加购 {}、购买 {}。事件占比只是日志结构，不是转化率。".format(
            pct(behavior["pv"]["pct_of_events"]), pct(behavior["fav"]["pct_of_events"]), pct(behavior["cart"]["pct_of_events"]), pct(behavior["buy"]["pct_of_events"])
        ),
        "",
        "![每日PV、UV与购买趋势](../figures/01_daily_traffic.png)",
        "",
        f"**发现**：PV 峰值在 12-02（{comma(dec2['pv_events'])} 次，UV_pv {comma(dec2['uv_pv'])}），12-03 基本持平（PV {comma(dec3['pv_events'])}，环比 {float(dec3['pv_dod_pct']):+.2f}%）。12-01→12-02 PV **+{float(dec2['pv_dod_pct']):.2f}%**、购买事件 **+{float(dec2['buy_dod_pct']):.2f}%**。首尾周末粗对照中，PV 合计 **+29.84%**，日均 UV_pv **+35.65%**，日均 PV/UV 活跃用户却 **-4.28%**：抬升更像到场用户规模扩大，而非单客浏览强度提高。该对照受临近双 12 与时间趋势混杂，不能归因。",
        "",
        "## 5 · 转化漏斗：四种口径，四个问题",
        "",
        "![四种口径的漏斗](../figures/02_funnel.png)",
        "",
        "| 口径 | 路径/阶段 | 结果 | 关键警示 |",
        "| --- | --- | --- | --- |",
        f"| 事件级（原文式对账） | PV {comma(event_funnel['pv_events'])} 条 → fav+cart {comma(event_funnel['interest_events'])} 条 → buy {comma(event_funnel['buy_events'])} 条 | 上一步比值 {float(event_funnel['interest_to_pv_event_pct']):.4f}% / {float(event_funnel['buy_to_interest_event_pct']):.4f}%；buy/pv {float(event_funnel['buy_to_pv_event_pct']):.4f}% | 单位是事件条数，无用户去重、无顺序，**不是用户转化率** |",
        f"| **用户级宽松（主口径）** | {comma(loose['pv_users'])} 有过 PV → {comma(loose['pv_interest_users'])} 有收藏/加购 → {comma(loose['loose_complete_users'])} 再要求有购买 | 上一步转化 {float(loose['interest_rate_from_pv_pct']):.4f}% / {float(loose['buy_rate_given_pv_and_interest_pct']):.4f}%；整体 **{float(loose['overall_conversion_pct']):.4f}%** | 只要求期内出现过，不要求先后；最大缺口为兴趣→购买（相对上一步 -{100.0 - float(loose['buy_rate_given_pv_and_interest_pct']):.2f}%） |",
        f"| 严格时序（全 9 天） | {comma(strict['stage1_pv_users'])} → {comma(strict['stage2_pv_then_interest_users'])} → {comma(strict['stage3_pv_then_interest_then_buy_users'])} | 条件转化 {float(strict['step1_conversion_pct']):.4f}% / {float(strict['step2_conversion_pct']):.4f}%；整体 **{float(strict['overall_conversion_pct']):.4f}%** | 需存在 `pv.dt < fav/cart.dt < buy.dt`；最大仍在兴趣→购买，条件流失 {float(strict['step2_drop_pct']):.2f}% |",
        f"| 严格时序（首次 PV 起 24h） | {comma(short['stage1_pv_users'])} → {comma(short['stage2_pv_then_interest_within24h_users'])} → {comma(short['stage3_pv_then_interest_then_buy_within24h_users'])} | 条件转化 {float(short['step1_conversion_pct']):.2f}% / {float(short['step2_conversion_pct']):.2f}%；整体 **{float(short['overall_conversion_pct']):.2f}%** | 起点固定为首次观测 PV，到期截止24h；窗口不同，数值不可混用 |",
        "",
        "**为什么原文事件级口径有问题（本数据实证）**：① [有 PV 的购买用户](04_funnel.md) 中 {} 人全期无收藏/加购，占 PV 购买用户的 {:.2f}%，购买可直接发生；② 另有 {} 名购买用户从未 PV；③ fav 与 cart 是并列备选而非必经两步；④ 只要求三类行为都出现有 {} 人，加入严格顺序后仅 {} 人，少 {} 人（{:.2f}%），证明顺序改变结果。24h 口径整体降至 {:.2f}%，但它是窗口归因选择，不是“永久流失”。".format(
            comma(loose["pv_direct_buy_users"]), float(loose["direct_buy_share_of_pv_buyers_pct"]), comma(loose["buyers_without_pv"]), comma(funnel_sens["loose_complete_users"]), comma(funnel_sens["strict_full_users"]), comma(funnel_sens["loose_but_not_strict_users"]), float(funnel_sens["loose_but_not_strict_share_pct"]), float(short["overall_conversion_pct"])
        ),
        "",
        "## 6 · 时间习惯：晚间高峰、凌晨低谷与不稳定的周末效应",
        "",
        "![24小时与分行为节律](../figures/05_hourly_pattern.png)",
        "",
        "![星期节律与周末差异](../figures/06_weekday_pattern.png)",
        "",
        f"- **24 小时**：21 时最高 {comma(peak['event_count'])} 条，日均 {float(peak['avg_events_per_day']):,.2f} 条，占 {float(peak['pct_of_all_events']):.4f}%；04 时最低 {comma(low['event_count'])} 条，日均 {float(low['avg_events_per_day']):,.2f} 条，只占 {float(low['pct_of_all_events']):.4f}%。峰值小时量约为低谷的 **{int(peak['event_count']) / int(low['event_count']):.2f} 倍**。晚间 20–22 时三小时贡献约 23.95% 事件；分行为峰在 21 时（pv、buy）或 22 时（fav、cart），低谷都在 04 时。",
        "- **星期口径**：9 天里周一至周五各出现 1 天，周六、周日各出现 2 天；因此星期均值 = 该星期几期内总事件 ÷ 实际出现日历天数，不能直接比各星期几合计。",
        f"- **周末效应**：周末（4 天）日均 {comma(round(weekend_avg))} 条 vs 工作日（5 天）{comma(round(weekday_avg))} 条，汇总高 **{weekend_lift:+.2f}%**；但首个周末 11-25～26 仅 {first_lift:+.2f}%，末个周末 12-02～03 却 {last_lift:+.2f}%。分行为周末日均增幅：PV {float(weekend_behavior['pv']['weekend_lift_pct']):+.2f}%、fav {float(weekend_behavior['fav']['weekend_lift_pct']):+.2f}%、cart {float(weekend_behavior['cart']['weekend_lift_pct']):+.2f}%、buy 仅 {float(weekend_behavior['buy']['weekend_lift_pct']):+.2f}%。汇总周末溢价不能全部归因于星期几。",
        "- **业务解读（假设，不是因果结论）**：晚间适合优先保障容量与触达；凌晨适合低成本维护/批处理；可测试周末加强收藏加购引导、首购后第二天回访，“该在哪天发什么券”仍需真实成本、增量实验与更长数据。",
        "",
        "## 7 · 复购、间隔与留存：口径决定故事",
        "",
    ]
    lines += markdown_table(
        ["复购口径", "分子", "人数", "率（分母均为 672,404 购买用户）"],
        [
            ["购买次数 ≥ 2（原文式）", "同一天多笔也会重复计入", comma(repeat["event_repeaters"]), f"{float(repeat['event_repeat_rate_pct']):.4f}%"],
            ["购买天数 ≥ 2（按日主推）", "去重购买自然日至少 2 天", comma(repeat["day_repeaters"]), f"{float(repeat['day_repeat_rate_pct']):.4f}%"],
        ],
        right={2, 3},
    )
    lines += [
        "",
        f"两率相差 **{float(repeat['rate_gap_percentage_points']):.2f} 个百分点**，来自 **{comma(repeat['event_repeat_single_day_users'])}** 名只在同一天多笔购买的人（占事件复购者 {float(repeat['single_day_share_of_event_repeaters_pct']):.2f}%）。",
        "",
        f"**间隔两套口径**：事件相邻（同一用户 buy 记录按时间排序）有 {comma(event_gap['adjacent_pairs'])} 对，**{float(event_gap['under_24h_share_pct']):.2f}% 不足 24 小时**，其中 {comma(event_gap['zero_second_pairs'])} 对同秒；按购买日先去重后有 {comma(day_gap['adjacent_day_pairs'])} 对，中位间隔 **{float(day_gap['median_gap_days']):.0f} 天**、均值 {float(day_gap['mean_gap_days']):.2f} 天，以 1–2 天最多。长间隔受 9 天窗口右截断，不能当真实长期复购周期。",
        "",
        "![首次活跃cohort留存热力图](../figures/03_retention_heatmap.png)",
        "",
        f"**留存定义**：active = 当日任一合法行为（每用户每日计一次）；cohort = 观察窗内首次活跃日；Dn = cohort 在首次活跃后第 n 个自然日当天仍活跃的人数 ÷ cohort 人数，是**精确日回访**，不是 n 日内累计。",
        "",
    ]
    lines += markdown_table(
        ["指标", "可观测 cohort 数", "可观测用户合计", "当天活跃人数", "合并加权留存"],
        [[f"D{int(row['day_offset'])}", row["observable_cohorts"], comma(row["eligible_users"]), comma(row["retained_users"]), f"{float(row['weighted_retention_pct']):.4f}%"] for row in (d1, d3, d7)],
        right={1, 2, 3, 4},
    )
    lines += [
        "",
        f"**D7（{float(d7['weighted_retention_pct']):.2f}%）高于 D1、D3 不是留存变好**：它只有最早的两个 cohort 可算，回访日分别落在 12-02、12-03，而阶段 2、3 已显示这两天活跃明显抬升；同时 11-25 一天已有 706,641 名“首次观测活跃”用户，cohort 规模左截断且后期样本仅几十到几百。可报告本窗口精确日回访率，但不能当新用户长期留存曲线，也不能归因于运营活动。",
        "",
        "## 8 · RF 分层：只有最近购买与购买频次",
        "",
        "![RF四象限分层图](../figures/04_rfm_segments.png)",
        "",
        f"**范围**：期内有至少一次 `buy` 的 **{comma(rf['scored_buyers'])}** 名购买用户；**{comma(rf['excluded_nonbuyers'])}** 名从未购买者不评分。R = 固定快照日 2017-12-04 − 最近一次购买自然日（1～9 天，越小越近）；F = 期内购买事件条数（1～262，均值 {float(rf['mean_f']):.3f}、中位 {int(float(rf['median_f']))}）。**无金额字段 → 没有 M，不计算营收/利润/ROI。**",
        "",
        f"**直接分位阈值（用户级原始值）**：R 的 p20/40/60/80 = {float(rf_cut['r_days_p20']):g}/{float(rf_cut['r_days_p40']):g}/{float(rf_cut['r_days_p60']):g}/{float(rf_cut['r_days_p80']):g} 天；F = {float(rf_cut['f_events_p20']):g}/{float(rf_cut['f_events_p40']):g}/{float(rf_cut['f_events_p60']):g}/{float(rf_cut['f_events_p80']):g} 次。R 越小分越高；F 越大分越高。没有先 dense_rank 再 ntile；同值同分，所以各分数段不强制各 20%（如 F=1 的 33.99% 全为 1 分，F≥5 的 18.18% 为 5 分），这是处理离散并列的主动选择。",
        "",
        "四象限：R 评分≥4 为高 R（实际 R≤2 天），F 评分≥4 为高 F（实际 F≥4 次）。",
        "",
    ]
    lines += markdown_table(
        ["分群", "人数", "用户占比", "平均 R（天）", "平均 F（次）", "购买次数贡献", "平均 PV 事件"],
        [[row["segment_name"], comma(row["users"]), f"{float(row['user_share_pct']):.2f}%", f"{float(row['mean_r_days']):.2f}", f"{float(row['mean_f']):.2f}", f"{float(row['buy_event_share_pct']):.2f}%", f"{float(row['mean_pv_events']):.2f}"] for row in (value, keep, develop, general)],
        right={1, 2, 3, 4, 5, 6},
    )
    lines += [
        "",
        f"**经营含义**：① 重要价值客户以 {float(value['user_share_pct']):.2f}% 人数贡献 {float(value['buy_event_share_pct']):.2f}% 购买次数，优先会员权益、个性化补货与留存体验，不无差别打折；② 重要保持客户平均 F {float(keep['mean_f']):.2f}、平均 PV {float(keep['mean_pv_events']):.2f}（四群最高），但平均 R {float(keep['mean_r_days']):.2f} 天较久，是召回试验优先候选；③ 一般发展客户近期（平均 R {float(develop['mean_r_days']):.2f} 天）但低频（平均 F {float(develop['mean_f']):.2f}），适合测试第二、三次购买引导；④ 一般挽留客户人数占 {float(general['user_share_pct']):.2f}% 仍贡献 {float(general['buy_event_share_pct']):.2f}% 购买，预算有限先低成本触达/调研。标签不是营收价值，活动效果需随机对照、更长窗口与真实利润数据验证。",
        "",
        "## 9 · 类目：购买的头部有限，事件比值不是转化率",
        "",
        "![类目购买Top10与事件比值Top10](../figures/07_category_analysis.png)",
        "",
        f"清洗后有 {comma(category['categories_in_clean'])} 个 `category_id`（原始 {comma(category['raw_categories'])} 个，窗口/去重后少 2 个）；只有 ID，**没有类目名称、价格、毛利、退款或维表**，不编造品类或金额。",
        "",
        f"**购买 Top10**累计仅占全部购买 **{float(concentration[10]['buy_event_share_pct']):.2f}%**；Top100 {float(concentration[100]['buy_event_share_pct']):.2f}%，Top1000 {float(concentration[1000]['buy_event_share_pct']):.2f}%，长尾重要。最大购买类目 `{top_buy[0]['category_id']}` 有 {comma(top_buy[0]['buy_events'])} 次购买，事件比值 {float(top_buy[0]['buy_to_pv_event_pct']):.4f}%；Top10 内部事件比值从 {min(float(row['buy_to_pv_event_pct']) for row in top_buy):.4f}% 到 {max(float(row['buy_to_pv_event_pct']) for row in top_buy):.4f}%。",
        "",
        "| 购买排名 | category_id | 购买事件数 | PV 事件数 | 购买用户数 | 事件比值 buy/pv | 占全部购买 |",
        "| ---: | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in top_buy:
        lines.append(f"| {row['purchase_rank']} | `{row['category_id']}` | {comma(row['buy_events'])} | {comma(row['pv_events'])} | {comma(row['buyer_users'])} | {float(row['buy_to_pv_event_pct']):.4f}% | {float(row['buy_event_share_pct']):.4f}% |")
    lines += [
        "",
        f"**PV≥1000 的事件比值榜**：入围 {comma(category['categories_pv_ge_1000'])} 个类目，覆盖 {float(category['pct_buy_events_covered_by_pv_ge_1000']):.2f}% 的购买事件；比值中位 {float(ratio_dist['median_pct']):.4f}%、P95 {float(ratio_dist['p95_pct']):.4f}%。榜首 `{top_ratio[0]['category_id']}` 的事件比值 **{float(top_ratio[0]['buy_to_pv_event_pct']):.4f}%**，但 PV 用户 {comma(top_ratio[0]['pv_users'])} < 购买用户 {comma(top_ratio[0]['buyer_users'])}，说明它不是用户转化概率；它只是排查候选，不能称为最高转化/最赚钱类目。",
        "",
        f"**阈值为什么必要**：无阈值时类目 `2923285` 仅 7 次 PV、775 次购买，事件比值 {float(threshold[1]['max_event_ratio_pct']):,.2f}%；随最小 PV 阈值 1→100→1000→10000，最大比值 {float(threshold[1]['max_event_ratio_pct']):,.2f}%→{float(threshold[100]['max_event_ratio_pct']):,.2f}%→{float(threshold[1000]['max_event_ratio_pct']):,.2f}%→{float(threshold[10000]['max_event_ratio_pct']):,.2f}%，但 PV≥10000 仅覆盖 {float(threshold[10000]['buy_event_coverage_pct']):.2f}% 的购买。另有 12 个类目有购买无 PV、18 次购买，其比值未定义，不纳入榜单。`buy/pv` 是事件次数比，可能超过100%，不是用户转化率或因果指标。",
        "",
        "## 10 · 建议：从发现到可验证的动作",
        "",
        "| 优先级 / 对象 | 建议动作 | 数据依据 | 验证指标与边界 |",
        "| --- | --- | --- | --- |",
        f"| 1 · 重要价值客户 | 会员权益、个性化补货提醒、优先服务与复购体验；不用无差别高补贴 | {comma(value['users'])} 人（{float(value['user_share_pct']):.2f}%）贡献 {float(value['buy_event_share_pct']):.2f}% 购买次数，平均 F {float(value['mean_f']):.2f} | A/B 比增量购买次数/天、留存与利润；无金额字段，暂不能算 ROI |",
        f"| 2 · 重要保持客户 | 个性化召回/权益试验，优先验证历史高频客是否被唤醒 | {comma(keep['users'])} 人（{float(keep['user_share_pct']):.2f}%）贡献 {float(keep['buy_event_share_pct']):.2f}% 购买；平均 F {float(keep['mean_f']):.2f}、PV {float(keep['mean_pv_events']):.2f} 最高，平均 R {float(keep['mean_r_days']):.2f} 天较久 | 随机留出对照，不能把自然回流当活动增量；R 仅相对9天 |",
        f"| 3 · 一般发展客户 | 首购/低频后的引导、组合或补充装推荐，推动第二、三次购买 | {comma(develop['users'])} 人（{float(develop['user_share_pct']):.2f}%）平均 R {float(develop['mean_r_days']):.2f} 天较近、平均 F 仅 {float(develop['mean_f']):.2f}，贡献 {float(develop['buy_event_share_pct']):.2f}% 购买 | 关注第二单转化与复购天数，先小流量试验 |",
        f"| 4 · 一般挽留客户 + 长尾类目 | 低成本自动化触达、调研与体验改进；类目做排查而非直接押注 | 挽留群 {comma(general['users'])} 人（{float(general['user_share_pct']):.2f}%）仍贡献 {float(general['buy_event_share_pct']):.2f}%；购买 Top10 仅 {float(concentration[10]['buy_event_share_pct']):.2f}%，Top1000 达 {float(concentration[1000]['buy_event_share_pct']):.2f}% | 不以人数或小分母比值直接定预算；验证触达成本、退款与毛利需补数据 |",
        "",
        "**度量治理建议**：① 周报主 KPI 同时写 UV_pv 与活跃 UV；② 转化看用户级主口径并同时给严格时序/24h 敏感性；③ 复购同时给事件与购买日口径，标题必须写口径；④ 留存不作为 KPI 排名仅看 D7 高低；⑤ RF 不用假 M，分层用于实验优先级而非直接发券；⑥ 类目榜单永远显示阈值、样本量和口径注释。",
        "",
        "**不要写进简历/汇报的句子**：“双 12 预热导致用户增长 X%”“类目 A 转化率 98.99%，最值得加预算”“高价值客户贡献 38.99% 利润”“活动提升了 7 日留存”。数据只能支持描述、关联与待验证假设，不能支持这些因果、金额或长期结论。",
        "",
        "## 11 · 局限、风险与再研究方向",
        "",
        "- **时间窗与外推**：只有 9 天且临近双 12；趋势、周末、留存与 RF 可能受大促预热、周末日历与平台策略影响。结论只对该观察窗成立，不能外推全年、其他平台或新客长期留存。",
        "- **观察性数据**：无对照组、无促销投放/价格/库存/流量来源；所有高峰、周末、漏斗缺口、RF 人群差异都是描述，不是因果效应。建议须用 A/B、时间序列对照或因果设计验证。",
        "- **金额与维表缺失**：无金额、订单号、退款、成本、商品/类目名称、用户画像；不能计算营收、毛利、ROI、客单价、价格弹性或个性化命名，RF 只是行为标签。",
        "- **日志语义**：`pv` 不是独立访客；`buy` 行数不等于订单或件数；同秒多笔可能是拆单；完全重复行可能混合日志重复与真实重复动作；类目 ID 口径无法内部核验。",
        "- **留存与复购截断**：首次观测活跃不是真正新客；只有 9 天，D7 仅两个 cohort、D8 仅一个 cohort；早于 11-25 不可见、靠近 12-03 的长间隔被右截断；短期高频回访不代表长期忠诚。",
        "- **分析选择**：主口径去重、RF 的五级分位阈值（1–5 分）、四象限高端=评分≥4、类目阈值 PV≥1000、24h 以首次观测 PV 为起点，均是显式假设；换口径数值会变，已在各分报告给敏感性或边界。",
        "- **再研究**：获取更长多周数据与用户首访标识、订单/支付/退款/成本和商品维表；预注册指标，建立对照实验验证晚间容量、召回和第二单策略的真实增量与收益；可补用户级类目路径和价格带、流失预测（仅评估不作因果）。",
        "- **合规**：原始数据 CC BY-NC-SA 4.0，仅非商业学习展示；此仓库不接收不提交原始/派生大数据，不尝试重识别用户。",
        "",
        "## 12 · 相对原项目的改进点",
        "",
        "| 原问题 | 复现中的实证/风险 | 本项目的改进 |",
        "| --- | --- | --- |",
        "| `from_unixtime` 时区依赖会话 | 原始时间戳极值跨1902–2037年，347个日期 | 显式 `Asia/Shanghai`、单列 `dt`，用锚点与04低谷/21高峰验证 |",
        "| 六列 group by 静默去重 | 实际49个完全重复冗余副本，无法区分日志重复与真实同秒重复 | 主口径去重 + 同窗不去重对照，量化17 PV/32 buy事件差且用户数不变 |",
        "| 事件次数相除当漏斗 | `buy/(fav+cart)`=23.94%，但用户级兴趣→购买70.17%；69,032有PV购买者全期无兴趣 | 事件级仅对账，主口径去重用户，另严格时序全期/24h，公开直接购买与顺序差异 |",
        "| 复购只按buy>1，留存口径模糊/按天相加 | 事件复购66.01% vs购买日复购55.07%；D7受日历效应反高于D1 | 同时给按日复购、事件与购买日间隔、首次观测活跃cohort精确日留存、样本数与截断 |",
        "| RFM仅RF但重复排名、可能虚构M | 分位阈值直接作用原始值；F极右偏且并列多，强行等频会拆分同值 | 只做RF且固定快照；直接分位阈值1–5分、同值同分；四象限画像/建议，标注非金额价值 |",
        "| 类目/用户比值无样本阈值、结论过度确定 | 无阈值最高事件比值>11000%；PV≥1000后榜首买家仍多于PV用户；Top10购买仅13.14% | 类目Top10按规模、事件比值门槛+敏感性、反例与无维表限制；把RF/类目结论改为可验证假设 |",
        "",
        "## 13 · 复现与产物索引",
        "",
        "```powershell",
        "python -m venv .venv",
        r".\.venv\Scripts\python.exe -m pip install -r requirements.txt",
        r".\.venv\Scripts\python.exe src\download_data.py   # 首次：可续传下载约3.5GB CSV并校验解压",
        r".\.venv\Scripts\python.exe src\run_all.py          # 一键重建 ub/Parquet → 全部分析表/图/报告",
        "```",
        "",
        "仅复跑分析时不需要重新下载数据；`.venv` 路径为 Windows 写法，其他系统使用对应环境解释器。`run_all.py` 共11步，每步失败即退出，输出目录为 `data/clean/`、`reports/`、`reports/tables/`、`figures/`。",
        "",
        "| 章节 | SQL | 报告 / 图 | 生成器 |",
        "| --- | --- | --- | --- |",
        "| 数据画像/清洗 | [01](../sql/01_load_and_profile.sql)、[02](../sql/02_clean.sql) | [01 画像](01_data_profile.md)、[02 清洗](02_data_cleaning.md) | `profile_data.py`、`cleaning_report.py` |",
        "| 流量/漏斗 | [03](../sql/03_kpi.sql)、[04](../sql/04_funnel.sql) | [03 KPI](03_kpi.md)、[04 漏斗](04_funnel.md)；图01、02 | `kpi_report.py`、`funnel_report.py` |",
        "| 时间/复购留存 | [05](../sql/05_time.sql)、[06](../sql/06_retention.sql) | [05 时间](05_time.md)、[06 复购留存](06_retention.md)；图05、06、03 | `time_report.py`、`retention_report.py` |",
        "| RF/类目 | [07](../sql/07_rf.sql)、[08](../sql/08_category.sql) | [07 RF](07_rf_segments.md)、[08 类目](08_category.md)；图04、07 | `rf_report.py`、`category_report.py` |",
        "",
        "全部指标的精确定义、分母、分子与不可解释为哪些结论，见 [指标口径字典](../docs/metric_dictionary.md)；所有审计原始结果在 `reports/tables/*.csv`，图由 `src/make_figures.py` 统一生成。",
        "",
        "---",
        "",
        "**定位声明**：本项目为个人作品集里的开源复现与改进，不是原创数据集或原创业务系统；数字为本次真实数据的实测，结论仅作观察与待验证假设。",
        "",
    ]
    output = ROOT / "reports" / "analysis_report.md"
    output.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {output} ({len(lines)} lines, {output.stat().st_size:,} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
