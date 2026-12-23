"""Monte Carlo on the driver-based plan.

The plan of step 2 is the centre. Each path adds shocks to volume, price, mix, FX and pre-tax margin of every segment.
  size         standard deviation of fiscal-year values, FY2018-FY2026 (margin: yearly change)
  co-movement  correlation of the quarterly series across all segments and drivers, shrunk 20% towards zero
  persistence  volume, price and mix deviations follow an AR(1) estimated on yearly data; margin deviations an AR(1) on the
               margin level; FX shocks are independent from year to year
Corporate pre-tax varies with its own history without the two impairment years (FY2019, FY2024).
Capital spending %, dividends per share and buybacks stay at plan, so net debt absorbs every shortfall.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..model.plan import SEGMENTS, YEARS, Assumptions

DRIVERS = ["volume", "price", "mix", "fx"]
SERIES = DRIVERS + ["margin"]
IMPAIRMENT_YEARS = (2019, 2024)
SHRINK = 0.20


@dataclass
class ShockModel:
    sd: np.ndarray  # length 25: series x segment, in percentage points
    corr: np.ndarray
    rho_growth: float
    rho_margin: float
    corporate_sd: float  # $m


def _ar1(x: np.ndarray) -> float:
    """Pooled AR(1) coefficient of the columns, each around its own mean."""
    z = x - x.mean(axis=0)
    return float((z[1:] * z[:-1]).sum() / (z[:-1] ** 2).sum())


def fit(drivers: pd.DataFrame, quarters: pd.DataFrame, segments: pd.DataFrame, first: int = 2018, last: int = 2026) -> ShockModel:
    d = drivers[(drivers["period"] != "FY") & drivers["fy"].between(first, last) & drivers["segment"].isin(SEGMENTS)]
    annual = d.groupby(["fy", "segment"])[DRIVERS].mean().unstack()
    w = segments.pivot_table(index=["fy", "segment"], columns="item", values="value")
    level = (w["pretax_income"] / w["revenue"] * 100).unstack()[SEGMENTS]
    sd = np.concatenate([annual[c][SEGMENTS].std().to_numpy() for c in DRIVERS] + [level.diff().loc[first:last].std().to_numpy()])

    q = quarters[quarters["segment"].isin(SEGMENTS)].assign(margin=lambda x: x["pretax_income"] / x["net_sales"] * 100)
    q = q.pivot_table(index=["fy", "period"], columns="segment", values="margin")[SEGMENTS]
    prior = q.copy()
    prior.index = pd.MultiIndex.from_tuples([(fy + 1, p) for fy, p in q.index], names=q.index.names)
    dm = (q - prior).dropna()
    wide = d.set_index(["fy", "period", "segment"])[DRIVERS].unstack()
    joint = pd.concat([wide[c][SEGMENTS] for c in DRIVERS] + [dm], axis=1, join="inner").dropna()
    corr = np.corrcoef(joint.to_numpy(), rowvar=False)
    corr = (1 - SHRINK) * corr + SHRINK * np.eye(len(corr))
    growth = np.concatenate([(annual[c][SEGMENTS] - annual[c][SEGMENTS].mean()).to_numpy() for c in ("volume", "price", "mix")], axis=1)
    corp = w.xs("Corporate", level="segment")["pretax_income"] / 1e6
    corp = corp.loc[first:last].drop([y for y in IMPAIRMENT_YEARS if first <= y <= last])
    return ShockModel(sd, corr, _ar1(growth), _ar1(level.loc[first - 1:last].to_numpy()), float(corp.std()))


@dataclass
class Shocks:
    """Deviations from plan. growth: paths x years x segments, in points, by driver; margin in points; corporate in $m."""
    growth: dict[str, np.ndarray]
    margin: np.ndarray
    corporate: np.ndarray


def zero(n: int = 1) -> Shocks:
    s = (n, len(YEARS), len(SEGMENTS))
    return Shocks({c: np.zeros(s) for c in DRIVERS}, np.zeros(s), np.zeros((n, len(YEARS))))


def draw(m: ShockModel, n: int = 10_000, seed: int = 11) -> Shocks:
    rng = np.random.default_rng(seed)
    T, k = len(YEARS), len(SEGMENTS)
    chol = np.linalg.cholesky(m.corr)
    e = rng.standard_normal((n, T, 5 * k)) @ chol.T * m.sd
    out = np.empty_like(e)
    g, fx, mg = slice(0, 3 * k), slice(3 * k, 4 * k), slice(4 * k, 5 * k)
    out[:, 0] = e[:, 0]
    for t in range(1, T):
        out[:, t, g] = m.rho_growth * out[:, t - 1, g] + np.sqrt(1 - m.rho_growth**2) * e[:, t, g]
        out[:, t, fx] = e[:, t, fx]
        out[:, t, mg] = m.rho_margin * out[:, t - 1, mg] + e[:, t, mg]
    return Shocks({c: out[:, :, i * k:(i + 1) * k] for i, c in enumerate(DRIVERS)}, out[:, :, mg],
                  rng.standard_normal((n, T)) * m.corporate_sd)


def run(a: Assumptions, s: Shocks, extra_interest: np.ndarray | None = None, debt_rate: float = 0.0, buybacks=None,
        extra_debt: np.ndarray | None = None) -> dict[str, np.ndarray]:
    """The plan's equations on arrays (paths x years). With zero shocks this equals model.plan.project (tested).

    extra_interest: $m a year not in the plan (refinancing at today's rates). debt_rate: pre-tax cost of net debt above plan.
    extra_debt: cumulative $m of extra borrowing by year (projects), without counting any return on it.
    """
    n, T = s.margin.shape[:2]
    at = lambda d, i: np.array([d[x][i] for x in SEGMENTS])
    prev = np.tile([a.base_sales[x] for x in SEGMENTS], (n, 1)).astype(float)
    prev_total = prev.sum(axis=1) + a.base_corporate_sales
    prev_shares, prev_debt = np.full(n, a.base_shares), np.full(n, a.base_net_debt)
    plan_debt = None if debt_rate == 0 else run(a, zero())["net_debt"][0]
    extra = np.zeros(T) if extra_interest is None else extra_interest
    more = np.zeros(T) if extra_debt is None else extra_debt
    bb = a.buybacks if buybacks is None else buybacks
    dps0 = a.base_dividends / a.base_shares
    out = {k: np.empty((n, T)) for k in ("sales", "organic", "ebt", "ebitda", "net_income", "fcf", "dividends", "net_debt", "leverage", "eps", "capex")}
    for t in range(T):
        plan_org = at(a.volume, t) + at(a.price, t) + at(a.mix, t)
        org = plan_org + s.growth["volume"][:, t] + s.growth["price"][:, t] + s.growth["mix"][:, t]
        sales = prev * (1 + (org + at(a.fx, t) + at(a.acquisitions, t) + s.growth["fx"][:, t]) / 100)
        total = sales.sum(axis=1) + a.corporate_sales[t]
        interest = extra[t] + (0 if plan_debt is None or t == 0 else debt_rate * (prev_debt - plan_debt[t - 1]))
        ebt = (sales * (at(a.ebt_margin, t) + s.margin[:, t] / 100)).sum(axis=1) + a.corporate_ebt[t] + s.corporate[:, t] - interest
        da = (sales * np.array([a.da_ratio[x] for x in SEGMENTS])).sum(axis=1) + a.corporate_da[t]
        ni = ebt * (1 - a.tax_rate)
        attributable = ni * (1 - a.nci_share)
        capex = a.capex_pct_sales[t] / 100 * total
        fcf = ni + da - a.nwc_pct_sales / 100 * (total - prev_total) - capex
        shares = prev_shares - bb[t] / a.share_price[t]
        dividends = dps0 * (1 + a.dividend_growth / 100) ** (t + 1) * shares
        debt = prev_debt + dividends + bb[t] + a.acquisition_cash[t] - fcf + (more[t] - (more[t - 1] if t else 0))
        ebitda = ebt + interest + a.net_interest[t] + da  # before all interest, so financing does not change it
        for k, v in (("sales", total), ("organic", (org * prev).sum(axis=1) / prev.sum(axis=1)), ("ebt", ebt), ("ebitda", ebitda),
                     ("net_income", attributable), ("fcf", fcf), ("dividends", dividends), ("net_debt", debt), ("leverage", debt / ebitda),
                     ("eps", attributable / ((shares + prev_shares) / 2)), ("capex", capex)):
            out[k][:, t] = v
        prev, prev_total, prev_shares, prev_debt = sales, total, shares, debt
    return out


def summary(r: dict[str, np.ndarray], items=("sales", "organic", "ebt", "eps", "fcf", "net_debt", "leverage")) -> pd.DataFrame:
    rows = []
    for k in items:
        for t, y in enumerate(YEARS):
            p5, p25, p50, p75, p95 = np.percentile(r[k][:, t], [5, 25, 50, 75, 95])
            rows.append({"item": k, "fy": y, "mean": r[k][:, t].mean(), "p5": p5, "p25": p25, "p50": p50, "p75": p75, "p95": p95})
    return pd.DataFrame(rows)
