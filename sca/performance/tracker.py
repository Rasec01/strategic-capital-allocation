"""In-year tracking: what the rest of the year must deliver to reach the plan.

required growth = (plan sales - sales to date) / prior-year sales of the remaining quarters - 1
  (also shown without the acquired sales the plan expects; none had been booked by the end of Q1)
required margin = (plan pre-tax - pre-tax to date) / remaining plan sales
Fabric & Home Care and Corporate are shown together: Habitat Care moved between them in Q1 FY2027 and
P&G has recast only that quarter, so only their sum compares with the plan's FY2026 base.
"""
from __future__ import annotations

import pandas as pd

JOINT = "Fabric & Home Care + Corporate"
MERGE = {"Fabric & Home Care": JOINT, "Corporate": JOINT}


def acquired_sales(a, year_index: int = 0) -> dict[str, float]:
    """Sales the plan expects from acquisitions in its first year, by segment ($m)."""
    return {s: a.base_sales[s] * v[year_index] / 100 for s, v in a.acquisitions.items() if v[year_index]}


def track(quarters: pd.DataFrame, plan: pd.DataFrame, fy: int, acquired: dict[str, float] | None = None) -> pd.DataFrame:
    q = quarters[quarters["segment"] != "Total P&G"].assign(segment=lambda d: d["segment"].replace(MERGE))
    q = q.groupby(["fy", "period", "segment"], as_index=False)[["net_sales", "pretax_income"]].sum()
    done = sorted(q[q["fy"] == fy]["period"].unique())
    p = plan[(plan["fy"] == fy) & plan["item"].isin(["sales", "ebt"]) & (plan["scope"] != "Group")]
    p = p.assign(scope=p["scope"].replace(MERGE)).pivot_table(index="scope", columns="item", values="value", aggfunc="sum")
    ytd = q[(q["fy"] == fy)].groupby("segment")[["net_sales", "pretax_income"]].sum()
    py = q[q["fy"] == fy - 1]
    py_ytd = py[py["period"].isin(done)].groupby("segment")[["net_sales", "pretax_income"]].sum()
    py_rest = py[~py["period"].isin(done)].groupby("segment")[["net_sales", "pretax_income"]].sum()
    t = pd.DataFrame({"plan_sales": p["sales"], "plan_ebt": p["ebt"], "ytd_sales": ytd["net_sales"], "ytd_ebt": ytd["pretax_income"],
                      "py_ytd_sales": py_ytd["net_sales"], "py_ytd_ebt": py_ytd["pretax_income"],
                      "py_rest_sales": py_rest["net_sales"], "py_rest_ebt": py_rest["pretax_income"]})
    t["acquired_sales"] = pd.Series(acquired or {}).reindex(t.index).fillna(0.0)
    t.loc["Group"] = t.sum()
    t["plan_growth"] = (t["plan_sales"] / (t["py_ytd_sales"] + t["py_rest_sales"]) - 1) * 100
    t["ytd_growth"] = (t["ytd_sales"] / t["py_ytd_sales"] - 1) * 100
    rest = t["plan_sales"] - t["ytd_sales"]
    t["required_growth"] = (rest / t["py_rest_sales"] - 1) * 100
    t["required_growth_ex_acquisitions"] = ((rest - t["acquired_sales"]) / t["py_rest_sales"] - 1) * 100
    t["ytd_margin"] = t["ytd_ebt"] / t["ytd_sales"] * 100
    t["py_ytd_margin"] = t["py_ytd_ebt"] / t["py_ytd_sales"] * 100
    t["required_margin"] = (t["plan_ebt"] - t["ytd_ebt"]) / rest * 100
    t["py_rest_margin"] = t["py_rest_ebt"] / t["py_rest_sales"] * 100
    return t.rename_axis("segment").reset_index().assign(fy=fy, through=done[-1])
