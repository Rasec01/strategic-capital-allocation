"""Waterfall charts for the README."""
from __future__ import annotations

import pandas as pd

from ..config import ROOT

UP, DOWN, TOTAL, INK, MUTED, GRID = "#2a78d6", "#e34948", "#8a8984", "#0b0b0b", "#52514e", "#e1e0d9"
FIGURES = ROOT / "docs" / "figures"


def waterfall(start, steps, end, title, subtitle, fmt, delta, path, floor) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"svg.fonttype": "none", "svg.hashsalt": "sca", "font.family": "sans-serif",
                         "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"]})
    fig, ax = plt.subplots(figsize=(10, 5.2), dpi=150)
    names = [start[0]] + [n for n, _ in steps] + [end[0]]
    level, tops = start[1], []
    ax.bar(0, start[1] - floor, bottom=floor, color=TOTAL, width=0.62)
    tops.append((0, start[1], fmt(start[1])))
    for i, (_, v) in enumerate(steps, 1):
        ax.bar(i, abs(v), bottom=min(level, level + v), color=UP if v >= 0 else DOWN, width=0.62)
        ax.plot([i - 1 + 0.31, i - 0.31], [level, level], color=MUTED, lw=0.8)
        tops.append((i, max(level, level + v), delta(v)))
        level += v
    n = len(names) - 1
    ax.plot([n - 1 + 0.31, n - 0.31], [level, level], color=MUTED, lw=0.8)
    ax.bar(n, end[1] - floor, bottom=floor, color=TOTAL, width=0.62)
    tops.append((n, end[1], fmt(end[1])))
    hi = max(t for _, t, _ in tops)
    for x, y, s in tops:
        ax.text(x, y + (hi - floor) * 0.015, s, ha="center", va="bottom", fontsize=10, color=INK)
    ax.set_ylim(floor, hi + (hi - floor) * 0.1)
    ax.set_xticks(range(len(names)), names, fontsize=9.5, color=MUTED)
    ax.set_yticks([])
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(length=0)
    fig.text(0.02, 0.955, title, fontsize=14, fontweight="bold", color=INK)
    fig.text(0.02, 0.905, subtitle.replace("$", r"\$"), fontsize=10, color=MUTED)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.87, bottom=0.12)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor="white", metadata={"Date": None})
    plt.close(fig)


def write_all(annual_pvm: pd.DataFrame, gm: pd.DataFrame, group: pd.DataFrame) -> None:
    r = annual_pvm[(annual_pvm["fy"] == 2026) & (annual_pvm["segment"] == "Group")].iloc[0]
    steps = [("Volume", r["volume"]), ("Price", r["price"]), ("Mix", r["mix"]), ("Foreign\nexchange", r["fx"]),
             ("Other", r["other"]), ("Corporate", r["corporate"]), ("Rounding", r["rounding"])]
    waterfall(("FY2025", r["base_sales"]), steps, ("FY2026", r["net_sales"]),
              f"Currency explains {r['fx'] / r['change']:.0%} of P&G's FY2026 sales growth",
              "Net sales, $ million. Sum of segment-level quarterly drivers. Axis starts at $83.5bn.",
              lambda v: f"{v:,.0f}", lambda v: f"{v:+,.0f}", FIGURES / "sales_bridge_fy2026.svg", 83500)

    b = gm[gm["fy"].between(2024, 2026)].groupby("category")["bps"].sum()
    m = 1 - group["cogs"] / group["revenue"]
    m0, m1 = m[2023] * 1e4, m[2026] * 1e4
    order = [("productivity", "Productivity\nsavings"), ("pricing", "Pricing"), ("input_costs", "Commodities,\ntariffs, freight"),
             ("mix", "Product\nmix"), ("reinvestment", "Product\nreinvestment"), ("fx", "Foreign\nexchange"),
             ("non_core", "Restruc-\nturing")]
    steps = [(lab, b[k]) for k, lab in order]
    steps.append(("Other and\nrounding", m1 - m0 - sum(v for _, v in steps)))
    waterfall(("FY2023", m0), steps, ("FY2026", m1),
              "Productivity and pricing rebuilt gross margin; mix and reinvestment took over half of it back",
              "Reported gross margin, % of sales; steps in basis points, FY2024–FY2026 combined. Axis starts at 45%.",
              lambda v: f"{v / 100:.1f}%", lambda v: f"{v:+.0f}", FIGURES / "gross_margin_bridge_fy2023_fy2026.svg", 4500)


def leverage_fan(table: pd.DataFrame, ceiling: float, path=FIGURES / "leverage_fan.svg") -> None:
    """Median and 5-95% / 25-75% bands of net debt / EBITDA. `table`: rows of simulate.summary for 'leverage'."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"svg.fonttype": "none", "svg.hashsalt": "sca", "font.family": "sans-serif",
                         "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"]})
    t = table[table["item"] == "leverage"]
    x = t["fy"].to_numpy()
    fig, ax = plt.subplots(figsize=(10, 4.8), dpi=150)
    ax.fill_between(x, t["p5"], t["p95"], color="#cde2fb", lw=0)
    ax.fill_between(x, t["p25"], t["p75"], color="#86b6ef", lw=0)
    ax.plot(x, t["p50"], color=UP, lw=2)
    ax.axhline(ceiling, color=DOWN, lw=1.5, ls=(0, (5, 3)))
    ax.text(x[0] + 0.03, ceiling + 0.03, f"Limit {ceiling:.2f}x", color=INK, fontsize=10)
    last = t.iloc[-1]
    for v, lab in ((last["p95"], "95th percentile"), (last["p75"], "75th"), (last["p50"], "median"), (last["p25"], "25th"), (last["p5"], "5th")):
        ax.text(x[-1] + 0.04, v, f"{v:.2f}x  {lab}", va="center", fontsize=9.5, color=INK)
    ax.set_xlim(x[0], x[-1] + 0.75)
    ax.set_ylim(0, None)
    ax.set_xticks(x, [f"FY{y}" for y in x], color=MUTED)
    ax.set_yticks([0, 0.5, 1.0, 1.5], ["0x", "0.5x", "1.0x", "1.5x"], color=MUTED)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for k in ("top", "right", "left"):
        ax.spines[k].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(length=0)
    fig.text(0.02, 0.945, "Funding the bolt-ons with debt leaves an even chance of breaking the leverage limit", fontsize=14, fontweight="bold", color=INK)
    fig.text(0.02, 0.89, "Net debt / EBITDA with the step-4 portfolio, no project returns counted. 10,000 paths; bands show 5-95% and 25-75%.", fontsize=10, color=MUTED)
    fig.subplots_adjust(left=0.05, right=0.98, top=0.85, bottom=0.08)
    fig.savefig(path, facecolor="white", metadata={"Date": None})
    plt.close(fig)
