"""Which projects to fund, and when: a mixed-integer programme solved with HiGHS (scipy.optimize.milp).

x[i, y] = 1 if project i starts in year y.
  maximise   sum of NPV_i / (1 + WACC)^(y - 2027) x[i, y]
  subject to
    yearly capex of the chosen projects <= uncommitted pool (bolt-ons are bought with debt, not from the pool)
    planned net debt + cumulative extra spending <= ceiling x EBITDA     (project returns are not counted)
    each project at most once; mandatory projects by FY2028; mutually exclusive groups; prerequisites
    at least one project in every segment
    optional: average NPV of the worst 10% of scenarios >= a floor      (Rockafellar-Uryasev linear form)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from .inputs import SPEND_YEARS, START_YEARS, Budget
from .projects import Project
from .scenarios import cvar

MANDATORY_BY = 2028


@dataclass
class Portfolio:
    starts: dict[str, int]  # project id -> start year
    npv: float
    capex: dict[int, float]
    acquisitions: dict[int, float]
    downside: float | None = None  # average of the worst 10% of scenarios

    @property
    def total(self) -> float:
        return sum(self.capex.values()) + sum(self.acquisitions.values())


def _spend(p: Project, start: int, year: int) -> float:
    k = year - start
    return p.capex * p.phase[k] if 0 <= k < len(p.phase) else 0.0


def describe(projects, starts, npvs, wacc, scen=None) -> Portfolio:
    ix = {p.id: i for i, p in enumerate(projects)}
    disc = {i: (1 + wacc) ** -(y - START_YEARS[0]) for i, y in starts.items()}
    val = sum(npvs[ix[i]] * disc[i] for i in starts)
    split = lambda kind: {y: sum(_spend(projects[ix[i]], s, y) for i, s in starts.items() if (projects[ix[i]].type == "bolt-on") == kind) for y in SPEND_YEARS}
    down = None
    if scen is not None:
        down = cvar(sum((scen[:, ix[i]] * disc[i] for i in starts), np.zeros(len(scen))))
    return Portfolio(dict(sorted(starts.items())), float(val), split(False), split(True), down)


def feasible(projects: list[Project], starts: dict[str, int], b: Budget, complete: bool = True) -> bool:
    ps = {p.id: p for p in projects}
    extra = 0.0
    for y in SPEND_YEARS:
        cx = sum(_spend(ps[i], s, y) for i, s in starts.items() if ps[i].type != "bolt-on")
        aq = sum(_spend(ps[i], s, y) for i, s in starts.items() if ps[i].type == "bolt-on")
        extra += cx + aq - b.pool_plan[y]
        if cx > b.pool_cap[y] + 1e-6 or extra > b.debt_room[y] + 1e-6:
            return False
    groups = [ps[i].exclusive for i in starts if ps[i].exclusive]
    if len(groups) != len(set(groups)):
        return False
    if any(ps[i].requires and starts.get(ps[i].requires, 9999) > s for i, s in starts.items()):
        return False
    if complete:
        if any(p.mandatory and starts.get(p.id, 9999) > MANDATORY_BY for p in projects):
            return False
        if {p.segment for p in projects} - {ps[i].segment for i in starts}:
            return False
    return True


def optimise(projects: list[Project], npvs: np.ndarray, wacc: float, b: Budget, scen: np.ndarray | None = None,
             floor: float | None = None, maximise_downside: bool = False, alpha: float = 0.10, extra_pool: float = 0.0,
             not_before: dict[str, int] | None = None, fixed: dict[str, int] | None = None) -> Portfolio:
    n, T = len(projects), len(START_YEARS)
    nx = n * T
    X = lambda i, t: i * T + t
    disc = np.array([(1 + wacc) ** -t for t in range(T)])
    risk = scen is not None and (floor is not None or maximise_downside)
    S = len(scen) if risk else 0
    nv = nx + (1 + S if risk else 0)  # x, then the value-at-risk level and the shortfalls
    A, lo, hi = [], [], []

    def add(row, lower, upper):
        A.append(row), lo.append(lower), hi.append(upper)

    cum = np.zeros(nv)
    planned = 0.0
    for y in SPEND_YEARS:
        pool, all_in = np.zeros(nv), np.zeros(nv)
        for i, p in enumerate(projects):
            for t, s in enumerate(START_YEARS):
                all_in[X(i, t)] = _spend(p, s, y)
                if p.type != "bolt-on":
                    pool[X(i, t)] = all_in[X(i, t)]
        add(pool, -np.inf, b.pool_cap[y] + extra_pool)
        cum = cum + all_in
        planned += b.pool_plan[y]
        add(cum.copy(), -np.inf, b.debt_room[y] + planned)
    ix = {p.id: i for i, p in enumerate(projects)}
    for i, p in enumerate(projects):
        row = np.zeros(nv)
        row[[X(i, t) for t in range(T)]] = 1
        add(row, 0, 1)
        if p.mandatory:
            r = np.zeros(nv)
            r[[X(i, t) for t, s in enumerate(START_YEARS) if s <= MANDATORY_BY]] = 1
            add(r, 1, 1)
        if p.requires:
            for t in range(T):  # started by t implies the prerequisite started by t
                r = np.zeros(nv)
                r[[X(i, u) for u in range(t + 1)]] = 1
                r[[X(ix[p.requires], u) for u in range(t + 1)]] = -1
                add(r, -np.inf, 0)
    for g in {p.exclusive for p in projects if p.exclusive}:
        r = np.zeros(nv)
        r[[X(i, t) for i, p in enumerate(projects) if p.exclusive == g for t in range(T)]] = 1
        add(r, 0, 1)
    for seg in {p.segment for p in projects}:
        r = np.zeros(nv)
        r[[X(i, t) for i, p in enumerate(projects) if p.segment == seg for t in range(T)]] = 1
        add(r, 1, np.inf)

    value = np.zeros(nv)
    for i in range(n):
        value[X(i, 0):X(i, 0) + T] = npvs[i] * disc
    lb, ub, integ = np.zeros(nv), np.ones(nv), np.ones(nv)
    for i, p in enumerate(projects):
        for t, s in enumerate(START_YEARS):
            if s < (not_before or {}).get(p.id, 0):
                ub[X(i, t)] = 0
            if (fixed or {}).get(p.id) == s:
                lb[X(i, t)] = 1
    if risk:
        lb[nx], ub[nx], integ[nx:] = -np.inf, np.inf, 0
        ub[nx + 1:] = np.inf
        for s in range(S):  # shortfall_s >= level - NPV_s
            r = np.zeros(nv)
            r[:nx] = (scen[s][:, None] * disc[None, :]).ravel()
            r[nx], r[nx + 1 + s] = -1, 1
            add(r, 0, np.inf)
        tail = np.zeros(nv)
        tail[nx], tail[nx + 1:] = 1, -1 / (alpha * S)
        if floor is not None:
            add(tail, floor, np.inf)
        if maximise_downside:
            value = tail
    res = milp(-value, constraints=LinearConstraint(np.array(A), lo, hi), integrality=integ, bounds=Bounds(lb, ub),
               options={"mip_rel_gap": 1e-6, "time_limit": 120})
    if res.x is None:
        raise RuntimeError(f"no feasible portfolio: {res.message}")
    starts = {p.id: START_YEARS[t] for i, p in enumerate(projects) for t in range(T) if res.x[X(i, t)] > 0.5}
    return describe(projects, starts, npvs, wacc, scen)


def greedy(projects: list[Project], score: dict[str, float], npvs: np.ndarray, wacc: float, b: Budget, scen=None) -> Portfolio:
    """What a ranked list does: mandatory first, then best score first, each at the earliest year that fits."""
    order = sorted(projects, key=lambda p: (not p.mandatory, -score[p.id]))
    starts: dict[str, int] = {}
    for _ in range(2):  # second pass picks up projects whose prerequisite came later in the ranking
        for p in order:
            if p.id in starts or (npvs[projects.index(p)] <= 0 and not p.mandatory):
                continue
            for y in START_YEARS:
                if feasible(projects, starts | {p.id: y}, b, complete=False):
                    starts[p.id] = y
                    break
    return describe(projects, starts, npvs, wacc, scen)


def frontier(projects, npvs, wacc, b, scen, points: int = 8) -> list[Portfolio]:
    top = optimise(projects, npvs, wacc, b, scen)
    safe = optimise(projects, npvs, wacc, b, scen, maximise_downside=True)
    out = [top]
    for f in np.linspace(top.downside, safe.downside, points)[1:]:
        p = optimise(projects, npvs, wacc, b, scen, floor=f - 1e-6 * abs(f))
        if p.starts != out[-1].starts:
            out.append(p)
    return out
