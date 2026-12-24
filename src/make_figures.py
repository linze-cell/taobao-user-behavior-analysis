"""Run analysis SQL against DuckDB and write the project figures to figures/."""

from __future__ import annotations

import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".venv" / "mplconfig"))

import duckdb  # noqa: E402
import matplotlib  # noqa: E402
import numpy as np  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

from sql_runner import load_named_queries, run_query  # noqa: E402


NAVY = "#17324D"
TEAL = "#0F8B8D"
ORANGE = "#D8663A"
PURPLE = "#7251A5"
GOLD = "#C18B24"
INK = "#243746"
MUTED = "#607381"
GRID = "#D7E0E8"
CANVAS = "#F7F9FB"
WEEKDAY_CN = {
    "Monday": "周一", "Tuesday": "周二", "Wednesday": "周三", "Thursday": "周四",
    "Friday": "周五", "Saturday": "周六", "Sunday": "周日",
}


def setup_style() -> None:
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Microsoft YaHei", "DengXian", "SimHei"],
        "axes.unicode_minus": False,
        "figure.facecolor": CANVAS,
        "axes.facecolor": CANVAS,
        "axes.edgecolor": GRID,
        "text.color": INK,
        "axes.labelcolor": MUTED,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.titlecolor": INK,
    })


def connect_db() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(str(ROOT / "data" / "clean" / "ub.duckdb"))
    conn.execute("SET threads=8")
    conn.execute("SET memory_limit='6GB'")
    return conn


def style_axis(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.spines["right"].set_visible(False)
    ax.tick_params(axis="both", labelsize=10, length=0, pad=6)


def kpi_figure(conn) -> Path:
    queries = load_named_queries(ROOT / "sql" / "03_kpi.sql")
    columns, rows = run_query(conn, queries["daily_kpis"])
    daily = [dict(zip(columns, row)) for row in rows]
    dates = [row["activity_date"] for row in daily]
    x = list(range(len(daily)))
    pv = [int(row["pv_events"]) for row in daily]
    uv = [int(row["uv_pv"]) for row in daily]
    buy = [int(row["buy_events"]) for row in daily]
    buyers = [int(row["buyer_users"]) for row in daily]
    if len(dates) != 9 or sum(pv) != 89660671 or sum(buy) != 2015807:
        raise AssertionError("Unexpected KPI data for figure")

    setup_style()
    fig = plt.figure(figsize=(13.5, 9.3))
    grid = fig.add_gridspec(2, 1, height_ratios=[1.34, 1.0], hspace=0.42)
    ax_pv = fig.add_subplot(grid[0])
    ax_buy = fig.add_subplot(grid[1], sharex=ax_pv)
    style_axis(ax_pv)
    style_axis(ax_buy)
    ax_pv.set_axisbelow(True)
    ax_buy.set_axisbelow(True)
    ax_pv.grid(axis="y", color=GRID, linewidth=0.9, linestyle=(0, (3, 4)))
    ax_buy.grid(axis="y", color=GRID, linewidth=0.9, linestyle=(0, (3, 4)))

    fig.text(
        0.065, 0.965, "淘宝用户行为 · 九日流量与购买趋势", fontsize=23, fontweight="bold", color=NAVY, va="top"
    )
    fig.text(
        0.065, 0.922,
        "2017-11-25 — 2017-12-03  ·  北京时间  ·  去重后的 100,095,182 条合法行为",
        fontsize=11.5, color=MUTED, va="top",
    )

    # A · traffic
    ax_pv.fill_between(x, pv, min(pv) * 0.955, color=NAVY, alpha=0.085, linewidth=0)
    line_pv, = ax_pv.plot(
        x, pv, color=NAVY, linewidth=2.8, marker="o", markersize=7, markerfacecolor="white",
        markeredgewidth=2.1, label="PV 事件数（左轴）", zorder=4,
    )
    ax_pv.set_ylim(min(pv) * 0.955, max(pv) * 1.075)
    ax_pv.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 1e6:.1f}M"))
    ax_pv.set_ylabel("PV 事件数（次）", color=NAVY, fontsize=11, labelpad=10)
    ax_pv.set_title("A  ·  流量：PV 与当日 PV 活跃用户", loc="left", fontsize=15, fontweight="bold", pad=14)
    ax_uv = ax_pv.twinx()
    ax_uv.spines["top"].set_visible(False)
    ax_uv.spines["left"].set_visible(False)
    ax_uv.spines["right"].set_color(TEAL)
    ax_uv.spines["bottom"].set_visible(False)
    ax_uv.tick_params(axis="y", colors=TEAL, labelsize=10, length=0, pad=5)
    line_uv, = ax_uv.plot(
        x, uv, color=TEAL, linewidth=2.4, linestyle=(0, (4, 2)), marker="s", markersize=5.5,
        markerfacecolor=CANVAS, markeredgewidth=1.8, label="PV 活跃用户数 UV（右轴）", zorder=3,
    )
    ax_uv.set_ylim(min(uv) * 0.935, max(uv) * 1.065)
    ax_uv.yaxis.set_major_formatter(
        FuncFormatter(lambda value, _: f"{value / 1e6:.2f}M" if value >= 1e6 else f"{value / 1e3:.0f}K")
    )
    ax_uv.set_ylabel("PV 活跃用户数（人）", color=TEAL, fontsize=11, labelpad=12)
    ax_pv.legend(
        handles=[line_pv, line_uv], loc="upper left", frameon=True, facecolor="#FFFFFF",
        edgecolor=GRID, framealpha=0.95, fontsize=10, borderpad=0.7, handlelength=2.7,
    )
    peak = max(x, key=lambda index: pv[index])
    ax_pv.annotate(
        f"12-02 峰值  {pv[peak] / 1e6:.2f}M\n当日 UV {uv[peak] / 1e3:.1f}K",
        xy=(peak, pv[peak]), xytext=(peak - 3.35, pv[peak] + 0.78e6),
        fontsize=10.5, color=NAVY, fontweight="bold", linespacing=1.45,
        arrowprops={"arrowstyle": "-", "color": TEAL, "linewidth": 1.3, "shrinkA": 2, "shrinkB": 5},
        bbox={"boxstyle": "round,pad=0.55", "facecolor": "#FFFFFF", "edgecolor": GRID, "linewidth": 0.9},
        zorder=6,
    )
    ax_pv.axvspan(peak - 0.5, peak + 1.5, color=TEAL, alpha=0.055, zorder=0)

    # B · purchases
    bars = ax_buy.bar(x, buy, width=0.55, color=ORANGE, alpha=0.88, zorder=3, label="购买事件数（左轴）")
    ax_buy.set_ylim(0, max(buy) * 1.26)
    ax_buy.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 1e3:.0f}K"))
    ax_buy.set_ylabel("购买事件数（次）", color=ORANGE, fontsize=11, labelpad=10)
    ax_buy.set_title("B  ·  购买：购买事件数与当日购买用户", loc="left", fontsize=15, fontweight="bold", pad=14)
    ax_buy.tick_params(axis="y", colors=ORANGE)
    ax_buy2 = ax_buy.twinx()
    ax_buy2.spines["top"].set_visible(False)
    ax_buy2.spines["left"].set_visible(False)
    ax_buy2.spines["right"].set_color(PURPLE)
    ax_buy2.spines["bottom"].set_visible(False)
    ax_buy2.tick_params(axis="y", colors=PURPLE, labelsize=10, length=0, pad=5)
    line_buyers, = ax_buy2.plot(
        x, buyers, color=PURPLE, linewidth=2.6, marker="D", markersize=6, markerfacecolor=CANVAS,
        markeredgewidth=1.9, label="购买用户数（右轴）", zorder=5,
    )
    ax_buy2.set_ylim(min(buyers) * 0.89, max(buyers) * 1.08)
    ax_buy2.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 1e3:.0f}K"))
    ax_buy2.set_ylabel("当日购买用户数（人）", color=PURPLE, fontsize=11, labelpad=12)
    ax_buy.legend(
        handles=[bars, line_buyers], loc="upper left", frameon=True, facecolor="#FFFFFF",
        edgecolor=GRID, framealpha=0.95, fontsize=10, borderpad=0.7,
    )
    buy_peak = max(x, key=lambda index: buy[index])
    ax_buy.annotate(
        f"购买峰值  {buy[buy_peak]:,} 次\n当日购买用户 {buyers[buy_peak]:,} 人",
        xy=(buy_peak, buy[buy_peak]), xytext=(buy_peak - 3.55, buy[buy_peak] * 1.08),
        fontsize=10, color=ORANGE, fontweight="bold", linespacing=1.35,
        arrowprops={"arrowstyle": "-", "color": ORANGE, "linewidth": 1.2, "shrinkA": 2, "shrinkB": 4},
        bbox={"boxstyle": "round,pad=0.45", "facecolor": "#FFFFFF", "edgecolor": GRID, "linewidth": 0.8},
        zorder=7,
    )

    labels = [f"{row['activity_date']:%m-%d}\n{WEEKDAY_CN.get(row['weekday_name'], row['weekday_name'])}" for row in daily]
    ax_buy.set_xticks(x, labels)
    ax_buy.set_xlim(-0.55, len(x) - 0.45)
    ax_buy.tick_params(axis="x", labelsize=10.5, pad=7)
    for ax in (ax_pv, ax_buy):
        ax.spines["bottom"].set_color("#AAB9C5")

    fig.text(
        0.065, 0.028,
        "口径：PV=行为 pv 的事件数；UV_pv=当日至少一次 pv 的去重用户数；购买用户=当日有 buy 的去重用户数。\n"
        "来源：阿里天池 UserBehavior 数据集（Kaggle 镜像，经清洗）；双轴量纲不同，不作高度直接比较。",
        fontsize=8.7, color=MUTED, va="bottom", linespacing=1.55,
    )
    fig.subplots_adjust(left=0.075, right=0.925, top=0.865, bottom=0.165)
    output = ROOT / "figures" / "01_daily_traffic.png"
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=165, facecolor=fig.get_facecolor(), bbox_inches="tight", pad_inches=0.28)
    plt.close(fig)
    print(f"Wrote {output} ({output.stat().st_size:,} bytes)", flush=True)
    return output


def weekly_cn(date_value) -> str:
    weekday_english = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][date_value.weekday()]
    return WEEKDAY_CN[weekday_english]


def funnel_figure(conn) -> Path:
    """Four different funnel questions, each with its own unit and starting base."""
    queries = load_named_queries(ROOT / "sql" / "04_funnel.sql")
    conn.execute(queries["_build_user_funnel"])

    def scalar(name: str) -> dict:
        columns, rows = run_query(conn, queries[name])
        if len(rows) != 1:
            raise AssertionError(f"Expected one row from {name}")
        return dict(zip(columns, rows[0]))

    ev = scalar("event_level_ratios")
    loose = scalar("user_level_loose")
    full = scalar("strict_funnel_full")
    short = scalar("strict_funnel_24h")
    setup_style()
    fig = plt.figure(figsize=(15.8, 11.7))
    fig.patch.set_facecolor("#EEF2F5")
    grid = fig.add_gridspec(
        2, 2, left=0.060, right=0.985, top=0.80, bottom=0.17, wspace=0.22, hspace=0.85
    )
    fig.text(
        0.060, 0.972, "淘宝用户行为 · 转化漏斗的四种口径", fontsize=24, fontweight="bold",
        color=NAVY, va="top",
    )
    fig.text(
        0.060, 0.930,
        "同一份 9 日数据，换成不同单位、顺序假设或时间窗，会得到不同的“转化率”。",
        fontsize=12, color=MUTED, va="top",
    )
    fig.text(
        0.060, 0.895,
        "主口径 B：用户级宽松漏斗（不要求先后）   ｜   事件级 A 仅供与原文对账   ｜   C / D 加入严格时序",
        fontsize=10.3, color=TEAL, va="top", fontweight="bold",
    )

    colors = [NAVY, TEAL, ORANGE]

    def draw_panel(
        ax, letter: str, title: str, subtitle: str, stages: list[tuple[str, int, str]],
        step_rates: list[float], overall_rate: float, note: str, muted: bool = False,
    ) -> None:
        # stages: (label, count, unit), top to bottom.
        counts = [item[1] for item in stages]
        positions = list(range(len(counts)))
        max_count = max(counts)
        ax.set_facecolor("#FFFFFF")
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.barh(
            positions, counts, height=0.55, color=colors, alpha=0.46 if muted else 1.0,
            edgecolor="none", zorder=2,
        )
        ax.set_yticks(positions, [item[0] for item in stages], fontsize=11.2, color=INK)
        ax.tick_params(axis="y", length=0, pad=10)
        ax.set_xticks([])
        ax.set_xlim(0, max_count * 1.69)
        ax.invert_yaxis()
        ax.set_ylim(len(counts) - 0.42, -0.58)
        ax.text(
            0.0, 1.17, f"{letter}  ·  {title}", transform=ax.transAxes, fontsize=15.5,
            fontweight="bold", color=NAVY, ha="left", va="center",
        )
        ax.text(
            0.0, 1.075, subtitle, transform=ax.transAxes, fontsize=9.8, color=MUTED,
            ha="left", va="center",
        )
        for index, (label, count, unit) in enumerate(stages):
            if index == 0:
                detail = f"{count:,} {unit}\n基准 100%"
            elif index == len(stages) - 1:
                detail = f"{count:,} {unit}\n上一步 {step_rates[index - 1]:.2f}%  ·  整体 {overall_rate:.2f}%"
            else:
                detail = f"{count:,} {unit}\n上一步 {step_rates[index - 1]:.2f}%"
            ax.text(
                count + max_count * 0.020, index, detail, fontsize=9.5, color=INK, va="center",
                ha="left", linespacing=1.35, fontweight="bold" if not muted else "normal",
                zorder=4,
            )
        ax.text(
            0.0, -0.25, note, transform=ax.transAxes, fontsize=9.7, color=ORANGE if not muted else MUTED,
            fontweight="bold", ha="left", va="center",
        )

    ax_a = fig.add_subplot(grid[0, 0])
    draw_panel(
        ax_a, "A", "事件级（仿原文口径，仅供对账）", "单位：事件条数 ｜ 非用户去重 ｜ 不要求先后顺序",
        [("PV 事件", int(ev["pv_events"]), "条"), ("收藏 + 加购事件", int(ev["interest_events"]), "条"), ("购买事件", int(ev["buy_events"]), "条")],
        [float(ev["interest_to_pv_event_pct"]), float(ev["buy_to_interest_event_pct"])],
        float(ev["buy_to_pv_event_pct"]),
        f"最大单步降幅：第 1 步 {100 - float(ev['interest_to_pv_event_pct']):.2f}%  ｜  比值不是用户转化率",
        muted=True,
    )
    ax_b = fig.add_subplot(grid[0, 1])
    draw_panel(
        ax_b, "B", "用户级宽松漏斗（主口径）", "单位：去重用户 ｜ 期内任意时刻出现即算 ｜ 不要求顺序",
        [("有过 PV", int(loose["pv_users"]), "人"), ("其中有 fav/cart", int(loose["pv_interest_users"]), "人"), ("其中再有 buy", int(loose["loose_complete_users"]), "人")],
        [float(loose["interest_rate_from_pv_pct"]), float(loose["buy_rate_given_pv_and_interest_pct"])],
        float(loose["overall_conversion_pct"]),
        f"最大单步降幅：第 2 步 {100 - float(loose['buy_rate_given_pv_and_interest_pct']):.2f}%  ｜  终点不含无兴趣的直接买家",
    )
    ax_c = fig.add_subplot(grid[1, 0])
    draw_panel(
        ax_c, "C", "严格时序 · 全 9 天", "存在 PV ＜ fav/cart ＜ buy ｜ 相邻步骤严格更晚的秒",
        [("有过 PV", int(full["stage1_pv_users"]), "人"), ("之后有 fav/cart", int(full["stage2_pv_then_interest_users"]), "人"), ("之后再购买", int(full["stage3_pv_then_interest_then_buy_users"]), "人")],
        [float(full["step1_conversion_pct"]), float(full["step2_conversion_pct"])],
        float(full["overall_conversion_pct"]),
        f"最大单步降幅：第 2 步 {float(full['step2_drop_pct']):.2f}%  ｜  比宽松主口径少 {int(loose['loose_complete_users']) - int(full['stage3_pv_then_interest_then_buy_users']):,} 人",
    )
    ax_d = fig.add_subplot(grid[1, 1])
    draw_panel(
        ax_d, "D", "严格时序 · 首次 PV 后 24h", "t0＝首次观测 PV ｜ t0 ＜ 兴趣 ＜ 购买 ≤ t0＋24h",
        [("有过 PV（起点）", int(short["stage1_pv_users"]), "人"), ("24h 内有 fav/cart", int(short["stage2_pv_then_interest_within24h_users"]), "人"), ("24h 内完成购买", int(short["stage3_pv_then_interest_then_buy_within24h_users"]), "人")],
        [float(short["step1_conversion_pct"]), float(short["step2_conversion_pct"])],
        float(short["overall_conversion_pct"]),
        f"最大单步降幅：第 2 步 {float(short['step2_drop_pct']):.2f}%  ｜  窗口不同，数值不可直接比较",
    )

    fig.text(
        0.060, 0.023,
        "口径：兴趣 = fav 或 cart 任一；购买 = buy。B 只要求期内出现，可能包含购买早于兴趣或同一秒的情况。A 不是转化率。\n"
        "C/D 要求同一用户存在严格递增的时间路径；D 以每人首次观测 PV 为唯一起点，24h 含终点，同一秒不算先后。数据：清洗后的 UserBehavior（100,095,182 条）。",
        fontsize=8.8, color=MUTED, va="bottom", linespacing=1.55,
    )
    output = ROOT / "figures" / "02_funnel.png"
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=165, facecolor=fig.get_facecolor(), bbox_inches="tight", pad_inches=0.27)
    plt.close(fig)
    print(f"Wrote {output} ({output.stat().st_size:,} bytes)", flush=True)
    return output


def hourly_figure(conn) -> Path:
    queries = load_named_queries(ROOT / "sql" / "05_time.sql")
    columns, rows = run_query(conn, queries["hourly_behavior_distribution"])
    long = [dict(zip(columns, row)) for row in rows]
    columns, rows = run_query(conn, queries["hourly_totals"])
    totals = [dict(zip(columns, row)) for row in rows]
    by_hour = {int(row["event_hour_beijing"]): row for row in totals}
    by_key = {(int(row["event_hour_beijing"]), row["behavior_type"]): row for row in long}
    hours = list(range(24))
    total_values = [int(by_hour[hour]["event_count"]) for hour in hours]
    peak_count = max(total_values)
    trough_count = min(total_values)
    peak_hour = total_values.index(peak_count)
    trough_hour = total_values.index(trough_count)
    if len(totals) != 24 or sum(total_values) != 100095182:
        raise AssertionError("Unexpected hourly data for figure")
    setup_style()
    fig = plt.figure(figsize=(15.5, 10.9))
    fig.patch.set_facecolor("#F3F6F8")
    grid = fig.add_gridspec(
        2, 1, height_ratios=[1.0, 1.18], left=0.075, right=0.965, top=0.825, bottom=0.145, hspace=0.47
    )
    fig.text(0.06, 0.973, "淘宝用户行为 · 24 小时活跃节律", fontsize=24, fontweight="bold", color=NAVY, va="top")
    fig.text(
        0.06, 0.932,
        "2017-11-25 — 2017-12-03  ·  北京时间  ·  清洗后 100,095,182 条合法行为  ·  9 个完整自然日",
        fontsize=11.3, color=MUTED, va="top",
    )

    ax_top = fig.add_subplot(grid[0])
    style_axis(ax_top)
    ax_top.set_facecolor("#FFFFFF")
    ax_top.set_axisbelow(True)
    ax_top.grid(axis="y", color=GRID, linewidth=0.9, linestyle=(0, (3, 4)))
    for hour, value in zip(hours, total_values):
        if hour == peak_hour:
            color = ORANGE
        elif hour == trough_hour:
            color = TEAL
        else:
            color = "#8FA8BB"
        ax_top.bar(hour, value, width=0.70, color=color, alpha=1.0 if hour in (peak_hour, trough_hour) else 0.72, zorder=3)
    ax_top.set_ylim(0, peak_count * 1.27)
    ax_top.set_xlim(-0.65, 23.65)
    ax_top.set_xticks(hours, [f"{hour:02d}" for hour in hours])
    ax_top.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 1e6:.1f}M"))
    ax_top.set_ylabel("四类行为合计事件数（条）", fontsize=11, color=INK, labelpad=10)
    ax_top.set_xlabel("北京时间（小时）", fontsize=10.5, color=MUTED, labelpad=8)
    ax_top.set_title("A  ·  全天合计：晚间 20–22 时是主高峰，凌晨 04 时最低", loc="left", fontsize=15.2, fontweight="bold", pad=16)
    peak = by_hour[peak_hour]
    trough = by_hour[trough_hour]
    ax_top.annotate(
        f"峰值  {peak_hour:02d} 时\n{peak_count:,} 条  ·  日均 {float(peak['avg_events_per_day']):,.2f} 条",
        xy=(peak_hour, peak_count), xytext=(14.5, peak_count * 1.060),
        fontsize=10.1, color=ORANGE, fontweight="bold", linespacing=1.4, va="center",
        arrowprops={"arrowstyle": "-", "color": ORANGE, "linewidth": 1.3, "shrinkA": 4, "shrinkB": 5},
        bbox={"boxstyle": "round,pad=0.48", "facecolor": "#FFFFFF", "edgecolor": GRID, "linewidth": 0.9},
        zorder=6,
    )
    ax_top.annotate(
        f"低谷  {trough_hour:02d} 时\n{trough_count:,} 条  ·  日均 {float(trough['avg_events_per_day']):,.2f} 条",
        xy=(trough_hour, trough_count), xytext=(5.8, peak_count * 0.39),
        fontsize=10.1, color=TEAL, fontweight="bold", linespacing=1.4, va="center",
        arrowprops={"arrowstyle": "-", "color": TEAL, "linewidth": 1.3, "shrinkA": 4, "shrinkB": 5},
        bbox={"boxstyle": "round,pad=0.48", "facecolor": "#FFFFFF", "edgecolor": GRID, "linewidth": 0.9},
        zorder=6,
    )

    ax_bottom = fig.add_subplot(grid[1])
    style_axis(ax_bottom)
    ax_bottom.set_facecolor("#FFFFFF")
    ax_bottom.set_axisbelow(True)
    ax_bottom.grid(axis="y", color=GRID, linewidth=0.9, linestyle=(0, (3, 4)))
    ax_bottom.axvspan(20.5, 22.5, color=ORANGE, alpha=0.065, zorder=0)
    palette = {"pv": NAVY, "fav": GOLD, "cart": TEAL, "buy": ORANGE}
    markers = {"pv": "o", "fav": "s", "cart": "D", "buy": "^"}
    labels = {"pv": "pv 浏览", "fav": "fav 收藏", "cart": "cart 加购", "buy": "buy 购买"}
    widths = {"pv": 2.7, "fav": 2.0, "cart": 2.1, "buy": 2.5}
    for behavior in ["pv", "fav", "cart", "buy"]:
        values = [float(by_key[(hour, behavior)]["pct_within_behavior"]) for hour in hours]
        behavior_peak = max(range(24), key=lambda hour: values[hour])
        ax_bottom.plot(
            hours, values, color=palette[behavior], linewidth=widths[behavior], marker=markers[behavior],
            markersize=5.0, markerfacecolor="#FFFFFF", markeredgewidth=1.6,
            label=f"{labels[behavior]} · 峰 {behavior_peak:02d} 时", zorder=4,
        )
        ax_bottom.scatter([behavior_peak], [values[behavior_peak]], s=54, color=palette[behavior], edgecolor="#FFFFFF", linewidth=1.1, zorder=6)
    ax_bottom.set_xlim(-0.65, 23.65)
    ax_bottom.set_xticks(hours, [f"{hour:02d}" for hour in hours])
    ax_bottom.set_ylim(0, 9.75)
    ax_bottom.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}%"))
    ax_bottom.set_ylabel("占该行为全期总次数的比例", fontsize=11, color=INK, labelpad=10)
    ax_bottom.set_xlabel("北京时间（小时）", fontsize=10.5, color=MUTED, labelpad=8)
    ax_bottom.set_title("B  ·  分行为的 24 小时节律：各自归一化后比较峰谷形状", loc="left", fontsize=15.2, fontweight="bold", pad=16)
    ax_bottom.legend(
        loc="upper center", bbox_to_anchor=(0.5, 1.015), ncol=4, fontsize=10.0, frameon=True,
        facecolor="#FFFFFF", edgecolor=GRID, framealpha=0.97, columnspacing=1.6, handlelength=2.5,
    )
    ax_bottom.text(
        21.5, 9.27, "20–22 时", ha="center", va="center", fontsize=9.5, color=ORANGE, fontweight="bold",
    )
    fig.text(
        0.06, 0.031,
        "口径：小时从北京时间 dt 提取；日均 = 该小时 9 天总次数 ÷ 9。B 图每条线各自除以该行为全期总次数，只比较小时形状，不代表绝对量级相同。\n"
        "四类合法行为为 pv / fav / cart / buy；总事件量以 A 图为准。来源：阿里天池 UserBehavior 数据集（Kaggle 镜像，经清洗）。",
        fontsize=8.8, color=MUTED, va="bottom", linespacing=1.55,
    )
    output = ROOT / "figures" / "05_hourly_pattern.png"
    fig.savefig(output, dpi=165, facecolor=fig.get_facecolor(), bbox_inches="tight", pad_inches=0.27)
    plt.close(fig)
    print(f"Wrote {output} ({output.stat().st_size:,} bytes)", flush=True)
    return output


def weekday_figure(conn) -> Path:
    queries = load_named_queries(ROOT / "sql" / "05_time.sql")
    columns, rows = run_query(conn, queries["weekday_totals"])
    weekdays = [dict(zip(columns, row)) for row in rows]
    columns, rows = run_query(conn, queries["weekend_weekday_by_behavior"])
    behavior_lift = [dict(zip(columns, row)) for row in rows]
    columns, rows = run_query(conn, queries["weekend_weekday_overall"])
    day_types = {row[0]: {"calendar_days": int(row[1]), "total_events": int(row[2]), "avg": float(row[3])} for row in rows}
    if len(weekdays) != 7 or len(behavior_lift) != 4:
        raise AssertionError("Unexpected weekday data for figure")
    weekday_avg = day_types["weekday_mon_fri"]["avg"]
    weekend_avg = day_types["weekend_sat_sun"]["avg"]
    pooled_lift = (weekend_avg / weekday_avg - 1.0) * 100.0
    columns_i, rows_i = run_query(conn, queries["weekend_instances_overall"])
    inst = [dict(zip(columns_i, row)) for row in rows_i]
    first_avg = next(row["avg_events_per_day"] for row in inst if row["weekend_instance"] == "first_weekend")
    last_avg = next(row["avg_events_per_day"] for row in inst if row["weekend_instance"] == "last_weekend")
    first_lift = (float(first_avg) / weekday_avg - 1.0) * 100.0
    last_lift = (float(last_avg) / weekday_avg - 1.0) * 100.0

    setup_style()
    fig = plt.figure(figsize=(15.6, 9.6))
    fig.patch.set_facecolor("#F3F6F8")
    grid = fig.add_gridspec(
        1, 2, width_ratios=[1.42, 1.0], left=0.065, right=0.975, top=0.78, bottom=0.205, wspace=0.27
    )
    fig.text(0.06, 0.974, "淘宝用户行为 · 星期节律与周末差异", fontsize=24, fontweight="bold", color=NAVY, va="top")
    fig.text(
        0.06, 0.931,
        "全 9 天 · 周六、周日各出现 2 天，周一至周五各 1 天  ·  按实际出现天数取日均后再比较",
        fontsize=11.3, color=MUTED, va="top",
    )
    ax_left = fig.add_subplot(grid[0, 0])
    style_axis(ax_left)
    ax_left.set_facecolor("#FFFFFF")
    ax_left.set_axisbelow(True)
    ax_left.grid(axis="y", color=GRID, linewidth=0.9, linestyle=(0, (3, 4)))
    names = {"Monday": "周一", "Tuesday": "周二", "Wednesday": "周三", "Thursday": "周四", "Friday": "周五", "Saturday": "周六", "Sunday": "周日"}
    x = list(range(7))
    values = [float(row["avg_events_per_calendar_day"]) for row in weekdays]
    colors = ["#6889A0"] * 5 + [ORANGE] * 2
    bars = ax_left.bar(x, values, width=0.62, color=colors, zorder=3)
    ax_left.set_xticks(
        x,
        [f"{names[row['weekday_name']]}\n×{int(row['calendar_days'])} 天" for row in weekdays],
    )
    ax_left.set_ylim(0, max(values) * 1.24)
    ax_left.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 1e6:.1f}M"))
    ax_left.set_ylabel("该星期几的日均事件数（条）", fontsize=11, color=INK, labelpad=10)
    ax_left.set_title("A  ·  各星期几的日均事件数", loc="left", fontsize=15.2, fontweight="bold", pad=16)
    overall_avg = sum(int(row["total_events"]) for row in weekdays) / 9.0
    ax_left.axhline(overall_avg, color=PURPLE, linewidth=1.5, linestyle=(0, (4, 3)), zorder=5)
    ax_left.text(
        -0.38, overall_avg + max(values) * 0.012, f"9 日整体日均 {overall_avg / 1e6:.2f}M",
        ha="left", va="bottom", fontsize=9.7, color=PURPLE, fontweight="bold",
        bbox={"boxstyle": "round,pad=0.18", "facecolor": "#FFFFFF", "edgecolor": "none", "alpha": 0.92},
    )
    for idx, (bar, row, value) in enumerate(zip(bars, weekdays, values)):
        lift = (value / weekday_avg - 1.0) * 100.0
        if idx < 5:
            label = f"{value / 1e6:.2f}M"
        else:
            label = f"{value / 1e6:.2f}M\n({lift:+.2f}%)"
        ax_left.text(
            bar.get_x() + bar.get_width() / 2, value + max(values) * 0.023, label,
            ha="center", va="bottom", fontsize=9.8 if idx < 5 else 9.3,
            color=INK if idx < 5 else ORANGE, fontweight="bold" if idx >= 5 else "normal", linespacing=1.35,
        )

    ax_right = fig.add_subplot(grid[0, 1])
    style_axis(ax_right)
    ax_right.set_facecolor("#FFFFFF")
    ax_right.set_axisbelow(True)
    ax_right.grid(axis="x", color=GRID, linewidth=0.9, linestyle=(0, (3, 4)))
    ordered = ["pv", "fav", "cart", "buy"]
    lift_lookup = {row["behavior_type"]: row for row in behavior_lift}
    palette = {"pv": NAVY, "fav": GOLD, "cart": TEAL, "buy": ORANGE}
    y_positions = list(range(len(ordered)))
    lifts = [float(lift_lookup[behavior]["weekend_lift_pct"]) for behavior in ordered]
    labels = {"pv": "pv 浏览", "fav": "fav 收藏", "cart": "cart 加购", "buy": "buy 购买"}
    ax_right.barh(y_positions, lifts, height=0.50, color=[palette[b] for b in ordered], zorder=3)
    ax_right.set_yticks(y_positions, [labels[b] for b in ordered], fontsize=11)
    ax_right.invert_yaxis()
    ax_right.set_xlim(0, max(lifts) * 1.35)
    ax_right.set_ylim(len(ordered) - 0.38, -0.62)
    ax_right.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}%"))
    ax_right.set_xlabel("周末日均相对工作日日均的增幅", fontsize=10.5, color=MUTED, labelpad=8)
    ax_right.set_title("B  ·  周末相对工作日的日均增幅（按行为）", loc="left", fontsize=15.0, fontweight="bold", pad=16)
    for ypos, lift in zip(y_positions, lifts):
        ax_right.text(lift + max(lifts) * 0.022, ypos, f"+{lift:.2f}%", va="center", ha="left", fontsize=11.0, color=INK, fontweight="bold")
    fig.text(
        0.06, 0.030,
        f"周末（4 个日历日）日均 {weekend_avg / 1e6:.2f}M，较工作日（5 天）{weekday_avg / 1e6:.2f}M 高 {pooled_lift:+.2f}%。但首个周末日均仅较工作日 {first_lift:+.2f}%，末个周末 {last_lift:+.2f}%。\n"
        "周末效应主要由临近双 12 的末周末（12-02～03）带动，不能把汇总差异全部归因于星期几；日均均按实际出现日历天数计算。来源：清洗后的 UserBehavior。",
        fontsize=8.8, color=MUTED, va="bottom", linespacing=1.55,
    )
    output = ROOT / "figures" / "06_weekday_pattern.png"
    fig.savefig(output, dpi=165, facecolor=fig.get_facecolor(), bbox_inches="tight", pad_inches=0.27)
    plt.close(fig)
    print(f"Wrote {output} ({output.stat().st_size:,} bytes)", flush=True)
    return output


def retention_figure(conn) -> Path:
    queries = load_named_queries(ROOT / "sql" / "06_retention.sql")
    for name, sql in queries.items():
        if name.startswith("_"):
            conn.execute(sql)
    columns, rows = run_query(conn, queries["retention_panel"])
    panel = [dict(zip(columns, row)) for row in rows]
    columns, rows = run_query(conn, queries["cohort_sizes"])
    cohorts = [dict(zip(columns, row)) for row in rows]
    columns, rows = run_query(conn, queries["retention_by_offset"])
    summary = {int(row[0]): {"weighted": float(row[4])} for row in rows}
    if len(panel) != 45 or len(cohorts) != 9:
        raise AssertionError("Unexpected retention panel shape for figure")
    cohort_order = [row["cohort_day"] for row in cohorts]
    matrix = np.full((9, 9), np.nan, dtype=float)
    for row in panel:
        matrix[cohort_order.index(row["cohort_day"]), int(row["day_offset"])] = float(row["retention_pct"])
    if not (np.nanmax(matrix) == 100.0 and np.isfinite(matrix).sum() == 45 and matrix[0, 0] == 100.0):
        raise AssertionError("Unexpected retention values for figure")
    setup_style()
    fig = plt.figure(figsize=(15.8, 10.7))
    fig.patch.set_facecolor("#F3F6F8")
    ax = fig.add_axes([0.275, 0.195, 0.665, 0.595])
    ax.set_facecolor("#E9EDEF")
    cmap = LinearSegmentedColormap.from_list(
        "retention_teal", ["#E9F5F0", "#B7E0D4", "#79C3B9", "#319A9C", "#176B80", "#17324D"]
    )
    cmap.set_bad("#E9EDEF")
    vmin, vmax = 55.0, 100.0
    image = ax.imshow(np.ma.masked_invalid(matrix), cmap=cmap, vmin=vmin, vmax=vmax, aspect="auto", interpolation="nearest")
    dates_cn = ["周六", "周日", "周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    row_labels = [
        f"{row['cohort_day']:%m-%d} {dates_cn[index]}  ·  n = {int(row['cohort_size']):,}"
        for index, row in enumerate(cohorts)
    ]
    ax.set_yticks(range(9), row_labels, fontsize=10.3, color=INK)
    ax.tick_params(axis="y", length=0, pad=10)
    column_labels = [
        "D0\n当日", "D1\n次日", "D2\n第2日", "D3\n第3日", "D4\n第4日",
        "D5\n第5日", "D6\n第6日", "D7\n第7日", "D8\n第8日",
    ]
    ax.set_xticks(range(9), column_labels, fontsize=10.0, color=INK)
    ax.xaxis.set_ticks_position("top")
    ax.xaxis.set_label_position("top")
    ax.tick_params(axis="x", length=0, pad=8)
    for label in ax.get_xticklabels():
        if label.get_text().startswith(("D1", "D3", "D7")):
            label.set_color(ORANGE)
            label.set_fontweight("bold")
    ax.set_xticks(np.arange(-0.5, 9, 1), minor=True)
    ax.set_yticks(np.arange(-0.5, 9, 1), minor=True)
    ax.grid(which="minor", color="#F3F6F8", linewidth=3.0)
    ax.tick_params(which="minor", bottom=False, left=False)
    for spine in ax.spines.values():
        spine.set_visible(False)
    for row in range(9):
        for column in range(9):
            value = matrix[row, column]
            if not np.isfinite(value):
                ax.text(column, row, "—", ha="center", va="center", fontsize=11, color="#A7B2BA")
                continue
            normalized = (value - vmin) / (vmax - vmin)
            color = "#FFFFFF" if normalized > 0.60 else NAVY
            label = "100%" if value == 100.0 else f"{value:.1f}%"
            ax.text(column, row, label, ha="center", va="center", fontsize=10.6, color=color, fontweight="bold")
    for column in (1, 3, 7):
        ax.add_patch(Rectangle((column - 0.5, -0.5), 1.0, 9.0, fill=False, edgecolor=ORANGE, linewidth=1.7, zorder=8))
    fig.text(0.058, 0.973, "淘宝用户行为 · 首次活跃 cohort 留存热力图", fontsize=24, fontweight="bold", color=NAVY, va="top")
    fig.text(
        0.058, 0.931,
        "行 = 观察窗内首次活跃日及 cohort 人数   ·   列 = 首次活跃日之后的第 n 个自然日当天仍有任意行为",
        fontsize=11.3, color=MUTED, va="top",
    )
    fig.text(
        0.058, 0.889,
        f"合并加权：D1 次日留存 {summary[1]['weighted']:.2f}%   ·   D3 第3日 {summary[3]['weighted']:.2f}%   ·   D7 第7日 {summary[7]['weighted']:.2f}%",
        fontsize=11.2, color=TEAL, fontweight="bold", va="top",
    )
    cax = fig.add_axes([0.275, 0.112, 0.29, 0.017])
    colorbar = fig.colorbar(image, cax=cax, orientation="horizontal", ticks=[60, 70, 80, 90, 100])
    colorbar.outline.set_visible(False)
    colorbar.ax.tick_params(labelsize=8.8, length=0, colors=MUTED, pad=3)
    colorbar.ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}%"))
    fig.text(0.275, 0.151, "格内颜色：当天活跃比例（百分比）", fontsize=9.3, color=MUTED, va="bottom")
    fig.text(0.60, 0.143, "橙色框 = 重点的 D1、D3、D7 列", fontsize=9.3, color=ORANGE, fontweight="bold", va="bottom")
    fig.text(
        0.058, 0.025,
        "口径：active = 当日有 pv/fav/cart/buy 任一合法行为；同一用户同一天只计一次。留存率 = 该 cohort 在首次活跃日后第 n 天仍活跃人数 ÷ cohort 人数。\n"
        "“—”浅灰格 = 尚未到期、不可观测（不是 0%）。D7 只有最早的 2 个 cohort 可观测，其回访日落在 12-02、12-03；时间短且受日历效应影响，不能当长期留存曲线。",
        fontsize=8.9, color=MUTED, va="bottom", linespacing=1.55,
    )
    output = ROOT / "figures" / "03_retention_heatmap.png"
    fig.savefig(output, dpi=165, facecolor=fig.get_facecolor(), bbox_inches="tight", pad_inches=0.27)
    plt.close(fig)
    print(f"Wrote {output} ({output.stat().st_size:,} bytes)", flush=True)
    return output


def rf_figure(conn) -> Path:
    queries = load_named_queries(ROOT / "sql" / "07_rf.sql")
    for name, sql in queries.items():
        if name.startswith("_"):
            conn.execute(sql)
    columns, rows = run_query(conn, queries["rf_segment_summary"])
    segments = [dict(zip(columns, row)) for row in rows]
    if len(segments) != 4 or sum(int(row["users"]) for row in segments) != 672404:
        raise AssertionError("Unexpected RF segment data for figure")
    palette = {
        "重要价值客户": ORANGE,
        "重要保持客户": PURPLE,
        "一般发展客户": TEAL,
        "一般挽留客户": "#6C8EA4",
    }
    setup_style()
    fig = plt.figure(figsize=(15.8, 10.7))
    fig.patch.set_facecolor("#F3F6F8")
    grid = fig.add_gridspec(
        1, 2, width_ratios=[1.13, 1.0], left=0.060, right=0.978, top=0.795, bottom=0.19, wspace=0.23
    )
    fig.text(0.060, 0.973, "淘宝用户行为 · RF 用户分层（不含金额 M）", fontsize=24, fontweight="bold", color=NAVY, va="top")
    fig.text(
        0.060, 0.931,
        "快照日 2017-12-04  ·  R = 距最近一次购买的天数（越小越近）  ·  F = 期内购买次数  ·  672,404 名购买用户纳入",
        fontsize=11.3, color=MUTED, va="top",
    )
    fig.text(
        0.060, 0.889,
        "用户级 R、F 直接取 20/40/60/80% 分位阈值映射 1–5 分；同值同分，不先排名再排名，所以各段人数不强制各占 20%。",
        fontsize=10.6, color=TEAL, fontweight="bold", va="top",
    )
    ax_left = fig.add_subplot(grid[0, 0])
    style_axis(ax_left)
    ax_left.set_facecolor("#FFFFFF")
    ax_left.set_axisbelow(True)
    ax_left.grid(axis="x", color=GRID, linewidth=0.9, linestyle=(0, (3, 4)))
    y_positions = list(range(len(segments)))
    users = [int(row["users"]) for row in segments]
    max_users = max(users)
    ax_left.barh(
        y_positions, users, height=0.55, color=[palette[row["segment_name"]] for row in segments],
        zorder=3,
    )
    ax_left.set_yticks(y_positions, [row["segment_name"] for row in segments], fontsize=11.2, color=INK)
    ax_left.tick_params(axis="y", length=0, pad=10)
    ax_left.invert_yaxis()
    ax_left.set_xlim(0, max_users * 1.72)
    ax_left.set_ylim(len(segments) - 0.40, -0.65)
    ax_left.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 10000:.0f}万"))
    ax_left.set_xlabel("纳入 RF 的购买用户数（万人）", fontsize=10.6, color=MUTED, labelpad=9)
    ax_left.set_title("A  ·  四群规模与购买次数贡献", loc="left", fontsize=15.2, fontweight="bold", pad=16)
    for y, row in zip(y_positions, segments):
        detail = (
            f"{int(row['users']):,} 人  ·  用户占比 {float(row['user_share_pct']):.2f}%\n"
            f"贡献购买次数 {float(row['buy_event_share_pct']):.2f}%"
        )
        ax_left.text(
            int(row["users"]) + max_users * 0.020, y, detail, va="center", ha="left",
            fontsize=9.6, color=INK, linespacing=1.38, fontweight="bold",
        )

    ax_right = fig.add_subplot(grid[0, 1])
    style_axis(ax_right)
    ax_right.set_facecolor("#FFFFFF")
    ax_right.set_axisbelow(True)
    ax_right.grid(color=GRID, linewidth=0.8, linestyle=(0, (3, 4)), alpha=0.8)
    ax_right.axvline(2.5, color="#AAB8C3", linewidth=1.1, linestyle=(0, (4, 3)), zorder=1)
    ax_right.axhline(3.5, color="#AAB8C3", linewidth=1.1, linestyle=(0, (4, 3)), zorder=1)
    xs = [float(row["mean_r_days"]) for row in segments]
    ys = [float(row["mean_f"]) for row in segments]
    sizes = [int(row["users"]) / 160.0 for row in segments]
    for row, x, y, size in zip(segments, xs, ys, sizes):
        ax_right.scatter(
            [x], [y], s=size, color=palette[row["segment_name"]], alpha=0.92,
            edgecolor="#FFFFFF", linewidth=2.0, zorder=4,
        )
    ax_right.set_xlim(0.6, 6.4)
    ax_right.set_ylim(0.65, 7.85)
    ax_right.set_xlabel("组内平均 R：距快照的天数（越小越近）", fontsize=10.6, color=MUTED, labelpad=9)
    ax_right.set_ylabel("组内平均 F：期内购买次数（次/人）", fontsize=10.6, color=INK, labelpad=10)
    ax_right.set_title("B  ·  四群位置：平均 R 与平均 F", loc="left", fontsize=15.2, fontweight="bold", pad=16)
    offsets = {
        "重要价值客户": (1.48, 7.10),
        "重要保持客户": (4.15, 6.80),
        "一般发展客户": (1.92, 2.52),
        "一般挽留客户": (4.55, 1.05),
    }
    aligns = {
        "重要价值客户": "left",
        "重要保持客户": "left",
        "一般发展客户": "left",
        "一般挽留客户": "right",
    }
    for row, x, y in zip(segments, xs, ys):
        name = row["segment_name"]
        tx, ty = offsets[name]
        ax_right.annotate(
            f"{name}\n均R {x:.2f} 天  ·  均F {y:.2f} 次", xy=(x, y), xytext=(tx, ty),
            fontsize=9.6, color=palette[name], fontweight="bold", ha=aligns[name], va="center",
            linespacing=1.36,
            arrowprops={"arrowstyle": "-", "color": palette[name], "linewidth": 1.1, "shrinkA": 3, "shrinkB": 6},
            zorder=6,
        )
    ax_right.text(0.985, 0.025, "气泡面积 ∝ 该群用户数", transform=ax_right.transAxes, ha="right", va="bottom", fontsize=9.2, color=MUTED)
    ax_right.text(0.985, 0.958, "右上：历史高频、较久未买", transform=ax_right.transAxes, ha="right", va="top", fontsize=8.9, color="#8A98A4")
    ax_right.text(0.015, 0.958, "左上：近期且高频", transform=ax_right.transAxes, ha="left", va="top", fontsize=8.9, color="#8A98A4")
    fig.text(
        0.060, 0.023,
        "四象限：R评分≥4 为高R（实际 R≤2 天），F评分≥4 为高F（实际 F≥4 次）；蓝色虚线仅为象限分界示意。群标签是经营假设，不是营收/利润结论。\n"
        "B 为四群的组均值气泡，不是每个用户散点；F 为去重后购买事件条数，不是订单数。字段无金额，只有 RF、没有 M；文件名沿用清单的 04_rfm_segments.png。来源：清洗后的 UserBehavior。",
        fontsize=8.8, color=MUTED, va="bottom", linespacing=1.55,
    )
    output = ROOT / "figures" / "04_rfm_segments.png"
    fig.savefig(output, dpi=165, facecolor=fig.get_facecolor(), bbox_inches="tight", pad_inches=0.27)
    plt.close(fig)
    print(f"Wrote {output} ({output.stat().st_size:,} bytes)", flush=True)
    return output


def category_figure(conn) -> Path:
    queries = load_named_queries(ROOT / "sql" / "08_category.sql")
    for name, sql in queries.items():
        if name.startswith("_"):
            conn.execute(sql)
    columns, rows = run_query(conn, queries["top10_by_buy_events"])
    top_buy = [dict(zip(columns, row)) for row in rows]
    columns, rows = run_query(conn, queries["top10_by_event_ratio_pv_ge_1000"])
    top_ratio = [dict(zip(columns, row)) for row in rows]
    if len(top_buy) != 10 or len(top_ratio) != 10:
        raise AssertionError("Unexpected category ranking sizes for figure")
    setup_style()
    fig = plt.figure(figsize=(15.8, 11.2))
    fig.patch.set_facecolor("#F3F6F8")
    grid = fig.add_gridspec(
        1, 2, width_ratios=[1.08, 1.0], left=0.075, right=0.982, top=0.79, bottom=0.165, wspace=0.28
    )
    fig.text(0.060, 0.973, "类目维度 · 购买规模与事件比值是两张不同的榜", fontsize=23, fontweight="bold", color=NAVY, va="top")
    fig.text(
        0.060, 0.931,
        "清洗后 9,437 个 category_id  ·  只有类目 ID，没有名称与价格  ·  buy/pv 是事件次数比，不是用户转化率",
        fontsize=11.1, color=MUTED, va="top",
    )
    ax_left = fig.add_subplot(grid[0, 0])
    style_axis(ax_left)
    ax_left.set_facecolor("#FFFFFF")
    ax_left.set_axisbelow(True)
    ax_left.grid(axis="x", color=GRID, linewidth=0.9, linestyle=(0, (3, 4)))
    y = list(range(10))
    buys = [int(row["buy_events"]) for row in top_buy]
    max_buys = max(buys)
    ax_left.barh(y, buys, height=0.62, color=ORANGE, alpha=0.90, zorder=3)
    ax_left.set_yticks(y, [f"#{row['purchase_rank']}   {row['category_id']}" for row in top_buy], fontsize=10.2, color=INK)
    ax_left.tick_params(axis="y", length=0, pad=9)
    ax_left.invert_yaxis()
    ax_left.set_xlim(0, max_buys * 1.58)
    ax_left.set_ylim(9.55, -0.65)
    ax_left.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 1000:.0f}K"))
    ax_left.set_xlabel("购买事件数（次）", fontsize=10.6, color=MUTED, labelpad=9)
    ax_left.set_title("A  ·  购买次数 Top 10 类目", loc="left", fontsize=15.2, fontweight="bold", pad=16)
    for index, row in enumerate(top_buy):
        ax_left.text(
            int(row["buy_events"]) + max_buys * 0.018, index,
            f"{int(row['buy_events']):,} 次  ·  占全部 {float(row['buy_event_share_pct']):.2f}%",
            va="center", ha="left", fontsize=9.5, color=INK, fontweight="bold",
        )

    ax_right = fig.add_subplot(grid[0, 1])
    style_axis(ax_right)
    ax_right.set_facecolor("#FFFFFF")
    ax_right.set_axisbelow(True)
    ax_right.grid(axis="x", color=GRID, linewidth=0.9, linestyle=(0, (3, 4)))
    ratios = [float(row["buy_to_pv_event_pct"]) for row in top_ratio]
    max_ratio = max(ratios)
    ax_right.barh(y, ratios, height=0.62, color=TEAL, alpha=0.90, zorder=3)
    ax_right.barh([0], [ratios[0]], height=0.62, color=PURPLE, alpha=0.95, zorder=4)
    ax_right.set_yticks(y, [f"#{row['ratio_rank']}   {row['category_id']}" for row in top_ratio], fontsize=10.2, color=INK)
    ax_right.tick_params(axis="y", length=0, pad=9)
    ax_right.invert_yaxis()
    ax_right.set_xlim(0, max_ratio * 1.62)
    ax_right.set_ylim(9.55, -0.65)
    ax_right.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}%"))
    ax_right.set_xlabel("事件次数比 buy/pv（%）", fontsize=10.6, color=MUTED, labelpad=9)
    ax_right.set_title("B  ·  PV ≥ 1,000 后事件比值 Top 10", loc="left", fontsize=15.2, fontweight="bold", pad=16)
    for index, row in enumerate(top_ratio):
        ax_right.text(
            float(row["buy_to_pv_event_pct"]) + max_ratio * 0.022, index,
            f"{float(row['buy_to_pv_event_pct']):.4f}%\nPV {int(row['pv_events']):,}  ·  购买 {int(row['buy_events']):,}",
            va="center", ha="left", fontsize=9.4, color=INK, linespacing=1.35, fontweight="bold",
        )
    fig.text(
        0.060, 0.026,
        "口径：A 按 buy 事件数降序；B 先要求该类目 pv_events≥1000，再按 buy_events/pv_events×100% 降序；两类榜口径不同，不能把 B 称作“用户转化率榜”。\n"
        "注意：buy/pv 是事件次数比且可超过100%。B 榜首 1030192 有 857 名购买用户、713 名 PV 用户，买家数大于 PV 用户数；榜单只是待排查候选，类目无名称、无价格，不能推断营收或利润。来源：清洗后的 UserBehavior。",
        fontsize=8.8, color=MUTED, va="bottom", linespacing=1.55,
    )
    output = ROOT / "figures" / "07_category_analysis.png"
    fig.savefig(output, dpi=165, facecolor=fig.get_facecolor(), bbox_inches="tight", pad_inches=0.27)
    plt.close(fig)
    print(f"Wrote {output} ({output.stat().st_size:,} bytes)", flush=True)
    return output


def main() -> int:
    conn = connect_db()
    try:
        kpi_figure(conn)
        funnel_figure(conn)
        hourly_figure(conn)
        weekday_figure(conn)
        retention_figure(conn)
        rf_figure(conn)
        category_figure(conn)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
