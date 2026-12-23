"""Price-volume-mix bridges in dollars.

Each quarter, P&G reports the percentage effect of volume, foreign exchange,
price, mix and other on every segment's net sales. The percentage is applied to
the same quarter's net sales a year earlier. Reported percentages are rounded,
so what they do not explain is shown as its own "rounding" bar, never spread
over the drivers. The full year is the sum of the four quarters.
"""
from __future__ import annotations

import pandas as pd

from ..data.quarters import prior_year_base

DRIVERS = ["volume", "price", "mix", "fx", "other"]
KEYS = ["fy", "period", "segment"]


def quarterly_pvm(quarters: pd.DataFrame, drivers: pd.DataFrame) -> pd.DataFrame:
    out = []
    for fy in sorted(quarters["fy"].unique()):
        base = prior_year_base(quarters, fy)
        if base.empty:
            continue
        cur = quarters[(quarters["fy"] == fy) & (quarters["segment"] != "Total P&G")]
        m = cur.merge(base[["period", "segment", "net_sales"]].rename(columns={"net_sales": "base_sales"}),
                      on=["period", "segment"])
        d = drivers[drivers["fy"] == fy][["period", "segment"] + DRIVERS]
        m = m.merge(d, on=["period", "segment"], how="left")
        for c in DRIVERS:  # Corporate has no reported drivers: its change is one bar
            m[c] = (m[c] / 100 * m["base_sales"]).fillna(0.0)
        m["change"] = m["net_sales"] - m["base_sales"]
        corp = m["segment"] == "Corporate"
        m["corporate"] = m["change"].where(corp, 0.0)
        m["rounding"] = (m["change"] - m[DRIVERS].sum(axis=1)).where(~corp, 0.0)
        out.append(m[KEYS + ["base_sales"] + DRIVERS + ["corporate", "rounding", "net_sales", "change", "source"]])
    return pd.concat(out, ignore_index=True)


def annual_pvm(q: pd.DataFrame) -> pd.DataFrame:
    """Sum of quarters by segment, plus the group. Only years with four quarters."""
    num = ["base_sales"] + DRIVERS + ["corporate", "rounding", "net_sales", "change"]
    full = q.groupby("fy")["period"].nunique()
    q = q[q["fy"].isin(full[full == 4].index)]
    seg = q.groupby(["fy", "segment"], as_index=False)[num].sum()
    grp = q.groupby("fy", as_index=False)[num].sum().assign(segment="Group")
    return pd.concat([seg, grp], ignore_index=True)[["fy", "segment"] + num].sort_values(["fy", "segment"]).reset_index(drop=True)
