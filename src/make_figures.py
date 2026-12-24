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


def main() -> int:
    conn = connect_db()
    try:
        kpi_figure(conn)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
