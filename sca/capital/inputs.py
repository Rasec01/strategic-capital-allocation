"""Build the evaluation context and the capital budget from the filings and the step-2 plan."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ..config import PROCESSED_DIR
from .evaluate import Context
from .projects import Project, build_projects
from .wacc import Wacc

AMORTISATION_FY2026 = 308.0  # intangibles, FY2026 10-K Note 4, $m
THORNE_PRICE = 3900.0  # 10-Q Q1 FY2027, Note 8
THORNE_SALES = 0.01 * 87032 / 0.75  # guidance rose one point for nine months of sales, annualised
SPEND_YEARS = [2027, 2028, 2029, 2030]
START_YEARS = [2027, 2028, 2029]
CAP_PCT = {2027: 5.5, 2028: 5.0, 2029: 5.0, 2030: 5.0}  # top of P&G's guidance: 4.5-5.5% for FY2027, 4-5% before
# Share of the strategic pool not yet committed. The 10-K shows $4,448m of construction in progress at June 2026,
# so near-term money is largely spoken for; the run-off pattern is an assumption.
UNCOMMITTED = {2027: 0.25, 2028: 0.50, 2029: 0.75, 2030: 1.00}
LEVERAGE_CEILING = 1.25  # net debt / EBITDA, policy assumption (the plan is at 1.16x after Thorne)


@dataclass
class Budget:
    pool_cap: dict[int, float]  # uncommitted strategic capex available at the top of the guidance band, $m
    pool_plan: dict[int, float]  # uncommitted strategic capex already inside the step-2 plan, $m
    debt_room: dict[int, float]  # ceiling x EBITDA - planned net debt, $m


def load(processed=PROCESSED_DIR) -> tuple[list[Project], Context, Budget, Wacc]:
    seg = pd.read_csv(processed / "segment_panel.csv")
    s = seg[seg["fy"] == 2026].pivot(index="segment", columns="item", values="value") / 1e6
    grp = pd.read_csv(processed / "group_panel.csv")
    g = grp[grp["fy"] == 2026].set_index("item")["value"] / 1e6
    plan = pd.read_csv(processed / "plan_base.csv")
    pg = plan[plan["scope"] == "Group"].pivot(index="fy", columns="item", values="value")
    w = Wacc()
    margin = ((s["pretax_income"] + s["dna"]) / s["revenue"]).drop("Corporate").to_dict()
    ctx = Context(wacc=round(w.wacc, 4), tax=round(g["income_tax"] / g["pretax_income"], 4), ebitda_margin=margin,
                  nwc_ratio=round(g["inventory"] / g["revenue"], 4), acquisition_multiple=round(THORNE_PRICE / THORNE_SALES, 2))
    upkeep = (g["dna"] - AMORTISATION_FY2026) / g["revenue"]  # maintenance spending = depreciation of plant (assumption)
    cap = {y: UNCOMMITTED[y] * (CAP_PCT[y] / 100 - upkeep) * pg.loc[y, "sales"] for y in SPEND_YEARS}
    inplan = {y: UNCOMMITTED[y] * (pg.loc[y, "capex"] - upkeep * pg.loc[y, "sales"]) for y in SPEND_YEARS}
    room = {y: LEVERAGE_CEILING * pg.loc[y, "ebitda"] - pg.loc[y, "net_debt"] for y in SPEND_YEARS}
    return build_projects(s["capex"].to_dict()), ctx, Budget(cap, inplan, room), w
