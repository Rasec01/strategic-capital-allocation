"""Signals that would change the recommendation, solved from the model instead of set by judgement."""
from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
from scipy.optimize import brentq

from ..capital.evaluate import cash_flows, measures
from ..capital.inputs import LEVERAGE_CEILING, SPEND_YEARS
from ..capital.optimise import describe, optimise
from ..model.plan import YEARS
from .simulate import run, zero
from .stress import pause


def borrowing(projects, starts: dict[str, int], budget, wacc: float) -> np.ndarray:
    """Cumulative spending on the chosen projects beyond what the plan already holds, $m."""
    c = describe(projects, starts, np.zeros(len(projects)), wacc)
    e = np.cumsum([c.capex[y] + c.acquisitions[y] - budget.pool_plan[y] for y in SPEND_YEARS])
    return np.append(e, e[-1])[: len(YEARS)]


def lower_buybacks(a, extra: np.ndarray) -> list[float]:
    return [b - max(c, 0) for b, c in zip(a.buybacks, np.diff(np.append(0, np.maximum(extra, 0))))]


def margin_for_limit(a, extra, buybacks, group: pd.Series, limit: float = LEVERAGE_CEILING, **kw) -> tuple[float, float]:
    """Average pre-tax margin of the remaining quarters of the first year: in the plan, and where leverage reaches the limit."""
    left = group["plan_sales"] - group["ytd_sales"]

    def gap(points):
        s = zero()
        s.margin[0, 0] = -points
        return run(a, s, extra_debt=extra, buybacks=buybacks, **kw)["leverage"][0, 0] - limit

    loss = brentq(gap, 0, 15) / 100 * group["plan_sales"]
    return 100 * (group["plan_ebt"] - group["ytd_ebt"]) / left, 100 * (group["plan_ebt"] - loss - group["ytd_ebt"]) / left


def break_even_wacc(project, ctx) -> float:
    """Cost of capital at which a project adds no value."""
    return brentq(lambda r: measures(project, dataclasses.replace(ctx, wacc=r))["npv"], ctx.wacc - 0.02, ctx.wacc + 0.08)


def delay_cost(projects, starts: dict[str, int], budget, ctx, year: int = 2028) -> tuple[float, dict[str, int]]:
    """NPV lost if no optional project starts in `year`, with everything after the approved ones re-optimised in the same budget, $m."""
    npvs = np.array([measures(p, ctx)["npv"] for p in projects])
    fixed = {k: v for k, v in starts.items() if v < year}  # already approved
    held = {p.id: year + 1 for p in projects if p.id not in fixed and not p.mandatory}
    best, late = optimise(projects, npvs, ctx.wacc, budget), optimise(projects, npvs, ctx.wacc, budget, not_before=held, fixed=fixed)
    return best.npv - late.npv, late.starts


def responses(a, scenarios, projects, starts, budget, wacc: float, **kw) -> pd.DataFrame:
    """Peak leverage of the recommended plan in each stress case, by response."""
    kept = {p.id for p in projects if p.mandatory or starts.get(p.id) == SPEND_YEARS[0]}
    base, stop = borrowing(projects, starts, budget, wacc), borrowing(projects, {k: v for k, v in starts.items() if k in kept}, budget, wacc)
    low = lower_buybacks(a, base)
    paused = pause(low)
    options = {"recommended": (base, low), "buybacks paused": (base, paused), "buybacks paused, later projects stopped": (stop, paused)}
    return pd.DataFrame([{"case": n, "response": o, "peak_leverage": run(a, s, extra_debt=e, buybacks=b, **kw)["leverage"][0].max()}
                         for n, s in scenarios.items() for o, (e, b) in options.items()])


def project_returns(projects, starts: dict[str, int], ctx) -> tuple[np.ndarray, np.ndarray]:
    """Rough yearly return of the funded projects: cumulative cash after tax, and EBITDA grossed up from it, $m.

    The main simulation leaves returns out, which is cautious. This shows how much that matters.
    """
    cash, ebitda = np.zeros(len(YEARS)), np.zeros(len(YEARS))
    for p in projects:
        for k, f in enumerate(cash_flows(p, ctx)["fcf"] if p.id in starts else []):
            t = starts[p.id] - YEARS[0] + k
            if t < len(YEARS):
                inflow = f + (p.capex * p.phase[k] if k < len(p.phase) else 0.0)
                cash[t] += inflow
                ebitda[t] += max(inflow, 0.0) / (1 - ctx.tax)
    return np.cumsum(cash), ebitda
