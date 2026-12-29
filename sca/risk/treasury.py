"""Treasury: liquidity without market access, refinancing, rating proxy and how to pay for the bolt-ons.

Balance-sheet facts come from the FY2026 10-K, Note 10, and are in $m.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .stress import PAUSED, pause
from ..model.plan import YEARS, Assumptions
from .simulate import run, zero

SOURCE_10K = "https://www.sec.gov/Archives/edgar/data/80424/000008042426000103/pg-20260630.htm"
MATURITIES = {2027: 6457.0, 2028: 2123.0, 2029: 1993.0, 2030: 3939.0, 2031: 2275.0}  # long-term debt
COMMERCIAL_PAPER = 4837.0
CASH = 9942.0
FACILITY_5Y, FACILITY_364D = 3200.0, 4800.0  # undrawn; no rating triggers or material-adverse-event clause
OLD_RATE = 0.033  # weighted average rate of long-term debt, after swaps
INTEREST_FY2026, OPERATING_INCOME_FY2026 = 877.0, 19748.0
# Damodaran's interest-coverage bands for large non-financial firms, January 2026. A rough proxy, not an agency method.
COVERAGE_BANDS = [(8.5, "AAA"), (6.5, "AA"), (5.5, "A+"), (4.25, "A"), (3.0, "A-"), (2.5, "BBB")]


def refinancing(new_rate: float) -> pd.DataFrame:
    """Extra yearly interest when maturing long-term debt rolls at today's rate. Half a year in the year of maturity."""
    rows, rolled = [], 0.0
    for y in YEARS:
        extra = (rolled + MATURITIES[y] / 2) * (new_rate - OLD_RATE)
        rolled += MATURITIES[y]
        rows.append({"fy": y, "maturing": MATURITIES[y], "rolled_total": rolled, "extra_interest": extra})
    return pd.DataFrame(rows)


def liquidity(a: Assumptions, results: dict[str, dict]) -> pd.DataFrame:
    """Twelve months from 30 June 2026 with the bond and commercial-paper markets closed.

    results: name -> output of simulate.run. The 364-day facility is counted separately because it must be renewed each October.
    """
    rows = []
    for name, r in results.items():
        fcf, div = r["fcf"][0, 0], r["dividends"][0, 0]
        for response, bb in (("as planned", a.buybacks[0]), (PAUSED, pause(a.buybacks)[0])):
            uses = MATURITIES[2027] + COMMERCIAL_PAPER + div + bb + a.acquisition_cash[0]
            own = CASH + fcf
            rows.append({"case": name, "response": response, "cash": CASH, "fcf": fcf, "facility_5y": FACILITY_5Y, "facility_364d": FACILITY_364D,
                         "debt_due": MATURITIES[2027] + COMMERCIAL_PAPER, "dividends": div, "buybacks": bb, "acquisition": a.acquisition_cash[0],
                         "surplus_without_364d": own + FACILITY_5Y - uses, "surplus": own + FACILITY_5Y + FACILITY_364D - uses,
                         "coverage": (own + FACILITY_5Y + FACILITY_364D) / uses})
    return pd.DataFrame(rows)


def rating_proxy(ebit: float, interest: float) -> tuple[float, str]:
    c = ebit / interest
    return c, next((r for lim, r in COVERAGE_BANDS if c > lim), "below BBB")


def financing_mix(a: Assumptions, amount: float, new_rate: float, first_year: int = 0) -> pd.DataFrame:
    """Pay for `amount` of acquisitions in FY2027 with debt, with lower buybacks, or half and half. No return is counted."""
    rows = []
    for name, share in (("new debt", 1.0), ("half and half", 0.5), ("lower buybacks", 0.0)):
        bb = list(a.buybacks)
        bb[first_year] -= amount * (1 - share)
        extra = [amount if t >= first_year else 0.0 for t in range(len(YEARS))]
        r = run(a, zero(), buybacks=bb, debt_rate=new_rate, extra_debt=np.array(extra))
        rows.append({"financing": name, "extra_debt": amount * share, "buybacks_fy2027": bb[0], "eps_fy2028": r["eps"][0, 1], "eps_fy2031": r["eps"][0, 4],
                     "leverage_fy2027": r["leverage"][0, 0], "leverage_fy2031": r["leverage"][0, 4]})
    return pd.DataFrame(rows)
