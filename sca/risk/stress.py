"""Stress cases on the plan. Three replay P&G's own history or are derived from it; one is hypothetical.

  input costs     segment pre-tax margins move as they did in FY2022 (10-K); half is recovered in FY2028, the rest in FY2029
  strong dollar   segment FX effects of FY2023 (earnings releases) hit FY2027, plus the gross-margin cost P&G reported that year
  price war       hypothetical: organic price -3 and volume -2 points in FY2027, -1 and -1 in FY2028; lost price falls to margin
  combined        all three together
Each is run with buybacks as planned and with buybacks paused from January 2027 to June 2028. What was bought back before that stays.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..model.calibrate import BUYBACKS_DONE
from ..model.plan import SEGMENTS, YEARS, Assumptions
from .simulate import DRIVERS, Shocks, run, zero

RECOVERY = np.array([1.0, 0.5, 0.0, 0.0, 0.0])
FX_GROSS_MARGIN_FY2023 = -0.57  # points of sales, from the step-3 gross-margin bridge (core less currency-neutral)
PRICE_WAR = {"price": [-3.0, -1.0, 0, 0, 0], "volume": [-2.0, -1.0, 0, 0, 0]}


def cases(a: Assumptions, drivers: pd.DataFrame, segments: pd.DataFrame) -> dict[str, Shocks]:
    w = segments.pivot_table(index=["fy", "segment"], columns="item", values="value")
    level = (w["pretax_income"] / w["revenue"] * 100).unstack()[SEGMENTS]
    cost = zero()
    cost.margin[0] = RECOVERY[:, None] * (level.loc[2022] - level.loc[2021]).to_numpy()

    d = drivers[(drivers["period"] != "FY") & (drivers["fy"] == 2023)].groupby("segment")["fx"].mean()
    dollar = zero()
    dollar.growth["fx"][0, 0] = d[SEGMENTS].to_numpy()
    dollar.margin[0] = FX_GROSS_MARGIN_FY2023

    war = zero()
    for k, v in PRICE_WAR.items():
        war.growth[k][0] = np.array(v, dtype=float)[:, None]
    m = np.array([a.ebt_margin[s][0] for s in SEGMENTS])
    price = np.cumsum(PRICE_WAR["price"]) / 100
    war.margin[0] = price[:, None] * (1 - m) / (1 + price[:, None]) * 100  # costs unchanged, so lost price is lost margin

    both = Shocks({k: cost.growth[k] + dollar.growth[k] + war.growth[k] for k in DRIVERS},
                  cost.margin + dollar.margin + war.margin, cost.corporate.copy())
    return {"plan": zero(), "input costs (FY2022 replay)": cost, "strong dollar (FY2023 replay)": dollar,
            "price war (hypothetical)": war, "combined": both}


PAUSED = "buybacks paused from January 2027"


def pause(buybacks) -> list[float]:
    """No buybacks from January 2027 to the end of FY2028."""
    return [min(BUYBACKS_DONE, buybacks[0]), 0.0] + list(buybacks[2:])


def table(a: Assumptions, scenarios: dict[str, Shocks], **kw) -> pd.DataFrame:
    paused = pause(a.buybacks)
    rows = []
    for name, s in scenarios.items():
        for response, bb in (("as planned", None), (PAUSED, paused)):
            r = run(a, s, buybacks=bb, **kw)
            rows.append({"case": name, "response": response, "eps_fy2027": r["eps"][0, 0], "eps_fy2028": r["eps"][0, 1], "eps_fy2031": r["eps"][0, 4],
                         "ebt_fy2027": r["ebt"][0, 0], "fcf_fy2027": r["fcf"][0, 0], "fcf_after_dividends_fy2027": r["fcf"][0, 0] - r["dividends"][0, 0],
                         "peak_leverage": r["leverage"][0].max(), "leverage_fy2031": r["leverage"][0, 4], "net_debt_fy2031": r["net_debt"][0, 4]})
    return pd.DataFrame(rows)


def reverse(a: Assumptions, metric: str, limit: float, **kw) -> float:
    """Permanent margin loss in every segment, in points, that takes a metric to its limit.

    metric: 'leverage' (highest year reaches the limit) or 'dividend_cover' (lowest year of FCF / dividends falls to it).
    """
    def gap(points: float) -> float:
        s = zero()
        s.margin[:] = -points
        r = run(a, s, **kw)
        return r["leverage"].max() - limit if metric == "leverage" else limit - (r["fcf"] / r["dividends"]).min()

    lo, hi = 0.0, 20.0
    if gap(lo) > 0:
        return 0.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if gap(mid) > 0 else (mid, hi)
    return hi
