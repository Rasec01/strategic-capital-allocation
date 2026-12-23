"""Project cash flows and value measures.

Year 0 is the year spending starts; benefits begin in year 1. Values are at the start year.
  EBITDA_t = p x (sales_t x segment EBITDA margin + savings_t) - launch cost
  NOPAT_t  = (EBITDA_t - depreciation_t) x (1 - tax)
  FCF_t    = NOPAT_t + depreciation_t - capex_t - change in working capital_t
  EVA_t    = NOPAT_t - WACC x opening invested capital
  NPV      = PV(FCF) = PV(EVA) + PV(residual value - closing capital)      (checked in tests)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .projects import BENEFIT_GROWTH, BOLT_ON, TYPES, Project


@dataclass(frozen=True)
class Context:
    wacc: float
    tax: float
    ebitda_margin: dict[str, float]  # by segment
    nwc_ratio: float  # stock held per $ of new sales
    acquisition_multiple: float  # price / sales


def cash_flows(p: Project, c: Context, sales_shock: float = 0.0, margin_shock: float = 0.0, delivery: float = 1.0) -> dict[str, np.ndarray]:
    """Yearly arrays. Shocks: % change in sales, change in margin (fraction), multiplier on delivered benefits."""
    t = TYPES[p.type]
    L = t["life"]
    n = L + 1
    capex, sales, savings, launch, dep, terminal = (np.zeros(n) for _ in range(6))
    for k, share in enumerate(p.phase):
        capex[k] = p.capex * share
    m = c.ebitda_margin.get(p.segment, 0.0) + margin_shock
    if p.type == "bolt-on":
        level = p.capex / c.acquisition_multiple * delivery * (1 + sales_shock)
        g_inf = BOLT_ON["terminal_growth"]
        for y in range(1, n):
            fade = max(0, y - BOLT_ON["fade_from"]) / (L - BOLT_ON["fade_from"])
            level *= 1 + BOLT_ON["growth"] + fade * (g_inf - BOLT_ON["growth"])
            sales[y] = level
        capex[1:] = BOLT_ON["reinvestment"] * sales[1:]
        dep[1:] = capex[1:]  # upkeep only; the purchase price is not amortised for tax (share deal)
    else:
        for y in range(1, n):
            ramp = t["ramp"][min(y, len(t["ramp"])) - 1]
            f = ramp * (1 + BENEFIT_GROWTH) ** (y - 1) * delivery * p.probability
            sales[y] = p.capex * p.sales_per_capex * f * (1 + sales_shock)
            savings[y] = p.capex * p.savings_rate * f
        launch[1] = p.capex * p.launch_rate
        for k, share in enumerate(p.phase):
            dep[k + 1:] += p.capex * share / (L - k)
    nwc = c.nwc_ratio * sales
    if p.type != "bolt-on":
        nwc[-1] = 0.0  # stock is released at the end of the project
    ebitda = sales * m + savings - launch
    nopat = (ebitda - dep) * (1 - c.tax)
    d_nwc = np.diff(nwc, prepend=0.0)
    if p.type == "bolt-on":
        d_nwc[1] -= c.nwc_ratio * p.capex / c.acquisition_multiple  # existing stock comes with the company
    fcf = nopat + dep - capex - d_nwc
    if p.type == "bolt-on":
        g = BOLT_ON["terminal_growth"]
        terminal[-1] = (nopat[-1] * (1 + g) - c.nwc_ratio * sales[-1] * g) / (c.wacc - g)
    capital = np.cumsum(capex - dep + d_nwc)
    eva = nopat.copy()
    eva[1:] -= c.wacc * capital[:-1]
    return {"capex": capex, "sales": sales, "ebitda": ebitda, "depreciation": dep, "nopat": nopat, "d_nwc": d_nwc, "fcf": fcf,
            "terminal": terminal, "capital": capital, "eva": eva}


def npv(rate: float, flows: np.ndarray) -> float:
    return float(np.sum(flows / (1 + rate) ** np.arange(len(flows))))


def irr(flows: np.ndarray, lo: float = -0.9, hi: float = 5.0) -> float:
    from scipy.optimize import brentq

    if npv(lo, flows) * npv(hi, flows) > 0:
        return float("nan")
    return float(brentq(lambda r: npv(r, flows), lo, hi, xtol=1e-12))


def payback(flows: np.ndarray) -> float:
    """Years from the start year until cumulative flows turn positive for good, interpolated."""
    cum = np.cumsum(flows)
    if cum[-1] < 0:
        return float("nan")
    last_neg = np.max(np.nonzero(cum < 0)[0]) if (cum < 0).any() else -1
    if last_neg < 0:
        return 0.0
    return float(last_neg + -cum[last_neg] / flows[last_neg + 1])


def measures(p: Project, c: Context) -> dict:
    f = cash_flows(p, c)
    total = f["fcf"] + f["terminal"]
    disc = (1 + c.wacc) ** np.arange(len(total))
    v = npv(c.wacc, total)
    spend = sum(p.capex * s / (1 + c.wacc) ** k for k, s in enumerate(p.phase))
    roic5 = f["nopat"][5] / f["capital"][4]
    return {"id": p.id, "name": p.name, "segment": p.segment, "type": p.type, "capex": p.capex, "npv": v, "irr": irr(total),
            "pi": 1 + v / spend, "payback": payback(total), "discounted_payback": payback(total / disc),
            "roic_year5": float(roic5), "pv_eva": float(np.sum(f["eva"] / disc)),
            "eva_year5": float(f["eva"][5]), "mandatory": p.mandatory, "exclusive": p.exclusive, "requires": p.requires}
