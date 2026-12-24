"""Run analysis SQL against DuckDB and write the project figures to figures/."""

from __future__ import annotations

import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".venv" / "mplconfig"))

import duckdb  # noqa: E402
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

from sql_runner import load_named_queries, run_query  # noqa: E402


NAVY = "#17324D"
TEAL = "#0F8B8D"
ORANGE = "#D8663A"
PURPLE = "#7251A5"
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


def main() -> int:
    conn = connect_db()
    try:
        kpi_figure(conn)
        funnel_figure(conn)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
