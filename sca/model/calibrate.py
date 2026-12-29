"""Base-case assumptions, built from the data layer and P&G's FY2027 guidance.

Each assumption carries its source in Assumptions.sources. Items marked
"assumption" are judgement calls, not disclosed figures, and are the obvious
candidates for the scenario and sensitivity work in later steps.
"""
from __future__ import annotations

import pandas as pd

from ..config import PROCESSED_DIR
from .plan import BASE, SEGMENTS, YEARS, Assumptions

LONG_RUN_ORGANIC = 3.0  # % group organic growth from FY2029 (assumption)
FY2027_ORGANIC = 2.0  # midpoint of P&G's 1–3% guidance
CAPEX_PCT = [5.0, 4.5, 4.5, 4.5, 4.5]  # FY2027 = midpoint of 4.5–5.5% guidance; later years assumption
SHARE_PRICE = 173.94  # close of 22 December 2026 (pginvestor.com)
DIVIDEND_GROWTH = 5.0  # % a year (assumption)
BUYBACKS = 5000.0  # $m a year; FY2027 guidance "approximately $5 billion", held flat (assumption after FY2027)
BUYBACKS_DONE = 2500.0  # $m bought back by December 2026: $1,250m in the first quarter (10-Q), the second assumed at the same pace
THORNE_PRICE = 3900.0  # $m, all-cash, closed 1 October 2026 (10-Q for the quarter ended 30 September 2026, Note 8)


def _load():
    seg = pd.read_csv(PROCESSED_DIR / "segment_panel.csv")
    grp = pd.read_csv(PROCESSED_DIR / "group_panel.csv")
    drv = pd.read_csv(PROCESSED_DIR / "sales_drivers.csv")
    segw = seg.pivot_table(index=["segment", "fy"], columns="item", values="value") / 1e6
    grpw = grp.pivot_table(index="fy", columns="item", values="value")
    return segw, grpw, drv


def segment_driver_history(drv: pd.DataFrame, first: int = 2017, last: int = 2026) -> pd.DataFrame:
    """Average quarterly volume, price and mix by segment over the history window (percentage points)."""
    q = drv[(drv["period"] != "FY") & drv["fy"].between(first, last)]
    return q.groupby("segment")[["volume", "price", "mix"]].mean()


def base_case() -> Assumptions:
    segw, grpw, drv = _load()
    hist = segment_driver_history(drv)
    a = Assumptions()
    base_sales = {s: float(segw.loc[(s, BASE), "revenue"]) for s in SEGMENTS}
    # scale so the sales-weighted segment organic growth equals the group target exactly
    total_hist = sum(base_sales[s] * float(hist.loc[s].sum()) for s in SEGMENTS) / sum(base_sales.values())

    # organic growth: FY2027 at the guidance midpoint, fading to the long-run rate by FY2029;
    # each segment keeps its own historical volume / price / mix composition
    targets = [FY2027_ORGANIC, (FY2027_ORGANIC + LONG_RUN_ORGANIC) / 2, LONG_RUN_ORGANIC, LONG_RUN_ORGANIC, LONG_RUN_ORGANIC]
    for s in SEGMENTS:
        for col, store in (("volume", a.volume), ("price", a.price), ("mix", a.mix)):
            store[s] = [float(hist.loc[s, col] * t / total_hist) for t in targets]
        a.fx[s] = [0.0] * len(YEARS)
        a.acquisitions[s] = [0.0] * len(YEARS)

    group_base = sum(base_sales.values()) + float(segw.loc[("Corporate", BASE), "revenue"])
    # Thorne: guidance moved all-in growth up one point (1–3% to 2–4%) for nine months of FY2027
    thorne_fy27 = 0.01 * group_base
    hc = base_sales["Health Care"]
    a.acquisitions["Health Care"][0] = round(float(thorne_fy27 / hc * 100), 2)
    hc27 = hc * (1 + (sum(a.volume["Health Care"][:1] + a.price["Health Care"][:1] + a.mix["Health Care"][:1]) + a.acquisitions["Health Care"][0]) / 100)
    a.acquisitions["Health Care"][1] = round(float(thorne_fy27 / 3 / hc27 * 100), 2)  # the remaining quarter in FY2028

    for s in SEGMENTS:
        r = segw.loc[(s, BASE)]
        a.ebt_margin[s] = [round(r["pretax_income"] / r["revenue"], 4)] * len(YEARS)
        a.da_ratio[s] = round(r["dna"] / r["revenue"], 4)
    seg_capex = {s: float(segw.loc[(s, BASE), "capex"]) for s in SEGMENTS}
    a.capex_share = {s: round(v / sum(seg_capex.values()), 4) for s, v in seg_capex.items()}
    a.capex_share[SEGMENTS[-1]] = round(1 - sum(a.capex_share[s] for s in SEGMENTS[:-1]), 4)

    corp = segw.xs("Corporate", level="segment")
    a.base_sales = base_sales
    a.base_corporate_sales = float(corp.loc[BASE, "revenue"])
    a.corporate_sales = [a.base_corporate_sales] * len(YEARS)
    a.corporate_ebt = [round(float(corp.loc[BASE - 1:BASE, "pretax_income"].mean()), 1)] * len(YEARS)
    a.corporate_da = [float(corp.loc[BASE, "dna"])] * len(YEARS)

    g = grpw.loc[BASE] / 1e6
    a.tax_rate = round(g["income_tax"] / g["pretax_income"], 4)
    a.nci_share = round((g["net_income_incl_nci"] - g["net_income"]) / g["net_income_incl_nci"], 4)
    a.nwc_pct_sales = round((g["receivables"] + g["inventory"] - g["payables"]) / g["revenue"] * 100, 2)
    a.net_interest = [round(g["interest_expense"] - g["interest_income"], 1)] * len(YEARS)
    a.capex_pct_sales = CAPEX_PCT
    a.dividend_growth = DIVIDEND_GROWTH
    a.buybacks = [BUYBACKS] * len(YEARS)
    a.acquisition_cash = [THORNE_PRICE] + [0.0] * (len(YEARS) - 1)
    a.share_price = [SHARE_PRICE] * len(YEARS)
    a.base_net_debt = round(g["debt_current"] + g["debt_noncurrent"] - g["cash"], 1)
    a.base_dividends = g["dividends_paid"]
    a.base_shares = grpw.loc[BASE, "diluted_shares"] / 1e6
    a.base_net_income = g["net_income"]
    a.base_eps = grpw.loc[BASE, "eps_diluted"]

    a.sources = {
        "base year": "FY2026 10-K XBRL (segment note and consolidated statements)",
        "volume/price/mix": f"segment averages of quarterly drivers FY2017–FY2026 from earnings releases, scaled so group organic growth = {FY2027_ORGANIC}% in FY2027 (midpoint of the 1–3% guidance, July 2026 release) and {LONG_RUN_ORGANIC}% from FY2029 (assumption)",
        "fx": "0: P&G's FY2027 guidance gives all-in = organic growth before the Thorne update",
        "acquisitions": "Thorne: October 2026 release raised all-in growth guidance by one point (to 2–4%) for nine months; remaining quarter in FY2028",
        "ebt margin": "FY2026 segment pre-tax margin held flat (assumption; tested against guidance in Checks)",
        "da ratio": "FY2026 segment D&A / sales",
        "capex": "FY2027 5.0% of sales = midpoint of the 4.5–5.5% guidance; 4.5% thereafter (assumption); split by FY2026 segment capex shares",
        "corporate": "sales and D&A at FY2026; pre-tax = average FY2025–FY2026",
        "net interest": "FY2026 interest expense less interest income (10-K), held flat; only used to get from pre-tax earnings to EBITDA",
        "tax rate": "FY2026 effective tax rate",
        "nwc": "FY2026 (receivables + inventory - payables) / sales",
        "dividends": f"FY2026 dividends paid, growing {DIVIDEND_GROWTH}% a year per share (assumption)",
        "buybacks": "FY2027 guidance 'approximately $5 billion', held flat (assumption)",
        "acquisition cash": "Thorne, $3.9 billion all-cash, 10-Q Q1 FY2027 Note 8",
        "share price": f"${SHARE_PRICE:.2f}, close of 22 December 2026, held flat (assumption; only converts buyback dollars to shares)",
    }
    return a
