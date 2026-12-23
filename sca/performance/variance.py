"""Budget vs actual in dollars. Budget = midpoint of P&G's initial guidance for the year.

Sales variance   = organic (actual less guided organic growth, on prior-year sales) + FX, portfolio and rounding.
Capex variance   = sales effect (guided % of sales x sales variance) + intensity (actual less guided % x actual sales).
Core EPS variance is in dollars per share, on the prior year's reported core EPS.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from ..config import RAW_DIR, filing_url
from ..data.releases import text_of

CORE_EPS_RE = [re.compile(r"Core EPS \$(\d+\.\d+) \$(\d+\.\d+)"),                     # results table: this year, prior year
               re.compile(r"FY ?.\d\d(?: CORE)?:[^$]*(?:\$[^$]*)?Core EPS \$(\d+\.\d+)")]  # older headline


def core_eps_panel(raw: Path = RAW_DIR, first_fy: int = 2016) -> pd.DataFrame:
    """Full-year core EPS as stated in each fourth-quarter release (FY table comes before the quarter table)."""
    out = []
    for f in json.loads((raw / "filings" / "manifest.json").read_text()):
        fy = int(f["filed"][:4])
        if f["kind"] != "earnings_release" or f["filed"][5:7] not in ("07", "08") or fy < first_fy:
            continue
        text = text_of(raw / "filings" / f["accession"] / f["document"])
        m = CORE_EPS_RE[0].search(text) if fy >= 2021 else CORE_EPS_RE[1].search(text)
        out.append({"fy": fy, "core_eps": float(m.group(1)), "quote": m.group(0),
                    "source": filing_url(f["accession"], f["document"])})
    return pd.DataFrame(out)


def variance_table(bva: pd.DataFrame, eps: pd.Series, group: pd.DataFrame, stage: str = "initial") -> pd.DataFrame:
    b = bva.assign(mid=(bva[f"{stage}_low"] + bva[f"{stage}_high"]) / 2).pivot(index="fy", columns="metric", values=["mid", "actual"])
    rev, capex = group["revenue"] / 1e6, group["capex"] / 1e6
    out = []
    for fy in b.index:
        if fy not in rev.index:
            continue
        mid, act, s0, s1 = b.loc[fy, "mid"], b.loc[fy, "actual"], rev[fy - 1], rev[fy]
        r = {"fy": fy, "stage": stage}
        if pd.notna(mid["all_in_sales_growth"]):
            r["sales_budget"] = s0 * (1 + mid["all_in_sales_growth"] / 100)
            r["sales_actual"], r["sales_var"] = s1, s1 - r["sales_budget"]
            r["sales_var_organic"] = s0 * (act["organic_sales_growth"] - mid["organic_sales_growth"]) / 100
            r["sales_var_fx_portfolio"] = r["sales_var"] - r["sales_var_organic"]
            if pd.notna(mid["capex_pct_sales"]):
                p = mid["capex_pct_sales"] / 100
                r["capex_budget"], r["capex_actual"] = p * r["sales_budget"], capex[fy]
                r["capex_var"] = r["capex_actual"] - r["capex_budget"]
                r["capex_var_sales"] = p * r["sales_var"]
                r["capex_var_intensity"] = capex[fy] - p * s1
        if pd.notna(mid["core_eps_growth"]) and fy - 1 in eps.index and fy in eps.index:
            r["core_eps_budget"] = eps[fy - 1] * (1 + mid["core_eps_growth"] / 100)
            r["core_eps_actual"], r["core_eps_var"] = eps[fy], eps[fy] - r["core_eps_budget"]
        out.append(r)
    return pd.DataFrame(out)
