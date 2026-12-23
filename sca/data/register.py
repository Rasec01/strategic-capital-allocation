"""Reviewed guidance register and the budget-vs-actual table.

The register keeps two points for each fiscal year: the initial guidance
(July/August release before the year starts) and the final guidance (last
release before the year ends). It is generated from the releases, then
reviewed by hand. Where the automatic reading was wrong, the corrected value is
written here with the reason, and the quote stays verbatim so the correction can
be checked. tests/test_guidance.py verifies every quote against its source.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..config import DATA_DIR

REGISTER = DATA_DIR / "reference" / "guidance_register.csv"
METRICS = ["organic_sales_growth", "all_in_sales_growth", "core_eps_growth", "capex_pct_sales", "fcf_productivity"]

# (target_fy, stage, metric) -> (low, high, reason)
OVERRIDES = {
    (2019, "final", "organic_sales_growth"): (4.0, 4.0, "revised 'from a range of two to four percent to a solid four percent'; the new figure is four"),
    (2019, "final", "fcf_productivity"): (100.0, 100.0, "revised 'from over 90% to at least 100%'; the new figure is 100"),
    (2025, "final", "all_in_sales_growth"): (0.0, 0.0, "'approximately in-line with the prior year' = 0%"),
    (2021, "final", "all_in_sales_growth"): (5.0, 6.0, "one sentence gives all-in and organic sales growth together; "
                                             "quote is its organic clause", "organic_sales_growth"),
}
# FY2023 guidance gave diluted EPS growth only (no core EPS range): kept as its own metric.
EXTRA_METRICS = {2023: ["diluted_eps_growth"], 2024: ["diluted_eps_growth"]}


def build_register(guidance: pd.DataFrame, first_fy: int = 2017, last_fy: int = 2027) -> pd.DataFrame:
    rows = []
    for fy in range(first_fy, last_fy + 1):
        g = guidance[guidance["target_fy"] == fy]
        initial = g[g["filed"].str[:7].isin([f"{fy - 1}-07", f"{fy - 1}-08"])]
        final = g[g["filed"] < f"{fy}-06-30"]
        for stage, frame in (("initial", initial), ("final", final)):
            if frame.empty:
                continue
            filed = frame["filed"].min() if stage == "initial" else frame["filed"].max()
            frame = frame[frame["filed"] == filed]
            for metric in METRICS + EXTRA_METRICS.get(fy, []):
                hit = frame[frame["metric"] == metric]
                ov = OVERRIDES.get((fy, stage, metric))
                if hit.empty and ov and len(ov) > 3:
                    # the figure sits in another metric's sentence of the same release
                    hit = frame[frame["metric"] == ov[3]].assign(metric=metric)
                if hit.empty:
                    continue
                r = hit.iloc[0].to_dict()
                low, high, reason = r["low"], r["high"], ""
                if ov:
                    low, high, reason = ov[:3]
                rows.append({"target_fy": fy, "stage": stage, "metric": metric, "low": low, "high": high,
                             "method": r["method"], "override_reason": reason, "quote": r["quote"],
                             "filed": r["filed"], "accession": r["accession"], "source": r["source"]})
    return pd.DataFrame(rows)


def load_register(path: Path = REGISTER) -> pd.DataFrame:
    return pd.read_csv(path, keep_default_na=False, na_values=[""])


def budget_vs_actual(register: pd.DataFrame, actuals: pd.DataFrame, group_wide: pd.DataFrame) -> pd.DataFrame:
    """One row per fiscal year and metric: initial and final guidance, actual, and where it landed."""
    act = actuals.pivot(index="fy", columns="metric", values="value")
    # capital spending as % of sales comes from the 10-K (XBRL), not from the release
    act["capex_pct_sales"] = (group_wide["capex"] / group_wide["revenue"] * 100).round(2)
    out = []
    for (fy, metric), g in register.groupby(["target_fy", "metric"]):
        rec = {"fy": fy, "metric": metric}
        for _, r in g.iterrows():
            rec[f"{r['stage']}_low"], rec[f"{r['stage']}_high"] = r["low"], r["high"]
        actual = act.loc[fy, metric] if fy in act.index and metric in act.columns else float("nan")
        rec["actual"] = actual
        lo, hi = rec.get("initial_low"), rec.get("initial_high")
        if pd.notna(actual) and lo is not None and pd.notna(lo):
            rec["vs_initial"] = "above" if actual > hi else "below" if actual < lo else "within"
        out.append(rec)
    return pd.DataFrame(out).sort_values(["metric", "fy"]).reset_index(drop=True)
