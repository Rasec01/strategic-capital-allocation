"""Scenarios of project NPV, used to measure portfolio downside.

Sales and margin shocks by segment are drawn with the volatility and correlation of P&G's own history:
yearly organic sales growth (earnings releases) and yearly change in pre-tax margin (10-K), FY2018-FY2026.
A shock is a permanent change in level after three years of such moves (random walk, sd x sqrt(3)).
Each project also has its own delivery risk by type (assumption, projects.TYPES).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .evaluate import Context, cash_flows, npv
from .projects import TYPES, Project

SEGMENTS = ["Beauty", "Grooming", "Health Care", "Fabric & Home Care", "Baby, Feminine & Family Care"]


def history(drivers: pd.DataFrame, segments: pd.DataFrame, first: int = 2018, last: int = 2026) -> tuple[pd.DataFrame, pd.DataFrame]:
    d = drivers[(drivers["period"] != "FY") & drivers["fy"].between(first, last)]
    org = d.groupby(["fy", "segment"])["organic_sales"].mean().unstack()[SEGMENTS] / 100
    w = segments.pivot_table(index=["fy", "segment"], columns="item", values="value")
    margin = (w["pretax_income"] / w["revenue"]).unstack()[SEGMENTS].diff().loc[first:last]
    return org, margin


def simulate(projects: list[Project], c: Context, org: pd.DataFrame, margin: pd.DataFrame, n: int = 500, seed: int = 7) -> np.ndarray:
    """NPV matrix, scenarios x projects, at each project's start year."""
    rng = np.random.default_rng(seed)
    joint = pd.concat([org, margin], axis=1).to_numpy()
    cov = np.cov(joint, rowvar=False) * 3
    z = rng.multivariate_normal(np.zeros(cov.shape[0]), cov, size=n)
    k = len(SEGMENTS)
    col = {s: i for i, s in enumerate(SEGMENTS)}
    out = np.empty((n, len(projects)))
    for j, p in enumerate(projects):
        sd = TYPES[p.type]["sd"]
        deliver = np.exp(rng.normal(-sd**2 / 2, sd, size=n))
        i = col.get(p.segment)
        for s in range(n):
            ds, dm = (z[s, i], z[s, k + i]) if i is not None else (0.0, 0.0)
            f = cash_flows(p, c, ds, dm, deliver[s])
            out[s, j] = npv(c.wacc, f["fcf"] + f["terminal"])
    return out


def cvar(values: np.ndarray, alpha: float = 0.10) -> float:
    """Average of the worst alpha share of outcomes."""
    v = np.sort(values)
    k = max(1, int(round(alpha * len(v))))
    return float(v[:k].mean())
