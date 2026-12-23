"""Pre-tax margin bridges by segment.

By segment: change in pre-tax margin = cost of goods + SG&A + other items, each as % of sales.
For the group: a rate effect (segments earning a different margin) plus a mix effect (sales moving
between segments of different profitability). Both identities are exact.
Cost lines by segment exist from FY2023, when P&G adopted ASU 2023-07 with recast comparatives.
"""
from __future__ import annotations

import pandas as pd


def _wide(segment_panel: pd.DataFrame) -> pd.DataFrame:
    w = segment_panel.pivot_table(index=["fy", "segment"], columns="item", values="value") / 1e6
    return w


def cost_bridge(segment_panel: pd.DataFrame) -> pd.DataFrame:
    w = _wide(segment_panel)
    grp = w.groupby("fy")[["revenue", "pretax_income", "cogs", "sga"]].sum(min_count=6)
    grp.index = pd.MultiIndex.from_tuples([(fy, "Group") for fy in grp.index], names=["fy", "segment"])
    w = pd.concat([w[["revenue", "pretax_income", "cogs", "sga"]], grp]).dropna()
    r = pd.DataFrame({"margin": w["pretax_income"] / w["revenue"], "cogs": -w["cogs"] / w["revenue"], "sga": -w["sga"] / w["revenue"]})
    r["other"] = r["margin"] - 1 - r["cogs"] - r["sga"]
    r = r.reset_index()
    prev = r.assign(fy=r["fy"] + 1)
    m = r.merge(prev, on=["fy", "segment"], suffixes=("", "_0"))
    m = m[m["segment"] != "Corporate"]
    out = m[["fy", "segment"]].copy()
    out["margin_prior"], out["margin"] = m["margin_0"] * 100, m["margin"] * 100
    for c in ("cogs", "sga", "other"):
        out[f"{c}_bps"] = (m[c] - m[f"{c}_0"]) * 1e4
    out["change_bps"] = (m["margin"] - m["margin_0"]) * 1e4
    return out.sort_values(["fy", "segment"]).reset_index(drop=True)


def rate_mix(segment_panel: pd.DataFrame) -> pd.DataFrame:
    """Group pre-tax margin change by segment: rate = w1·(m1−m0), mix = (w1−w0)·(m0−M0). Corporate included.

    Corporate's "margin" is not meaningful (large costs on small sales), so its whole contribution is one number.
    """
    w = _wide(segment_panel)[["revenue", "pretax_income"]].dropna()
    n = w.groupby("fy").size()
    out = []
    for fy in sorted(n[n == 6].index):
        if fy - 1 not in n.index or n[fy - 1] != 6:
            continue
        a, b = w.loc[fy - 1], w.loc[fy]
        W0, W1 = a["revenue"] / a["revenue"].sum(), b["revenue"] / b["revenue"].sum()
        m0, m1 = a["pretax_income"] / a["revenue"], b["pretax_income"] / b["revenue"]
        M0 = a["pretax_income"].sum() / a["revenue"].sum()
        for s in a.index:
            rate, mix = W1[s] * (m1[s] - m0[s]) * 1e4, (W1[s] - W0[s]) * (m0[s] - M0) * 1e4
            if s == "Corporate":
                out.append({"fy": fy, "segment": s, "rate_bps": 0.0, "mix_bps": 0.0, "corporate_bps": rate + mix})
            else:
                out.append({"fy": fy, "segment": s, "rate_bps": rate, "mix_bps": mix, "corporate_bps": 0.0})
    df = pd.DataFrame(out)
    df["total_bps"] = df[["rate_bps", "mix_bps", "corporate_bps"]].sum(axis=1)
    return df
