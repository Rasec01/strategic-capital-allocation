import itertools

import numpy as np
import pytest

from sca.capital import optimise as o
from sca.capital.evaluate import Context, cash_flows, irr, measures, npv
from sca.capital.inputs import SPEND_YEARS, START_YEARS, Budget
from sca.capital.projects import SEG, Project, build_projects
from sca.capital.scenarios import cvar
from sca.capital.wacc import Wacc
from sca.model.recalc import soffice

CTX = Context(wacc=0.08, tax=0.21, nwc_ratio=0.09, acquisition_multiple=3.4,
              ebitda_margin={SEG["BFF"]: 0.29, SEG["FHC"]: 0.27, SEG["BEA"]: 0.24, SEG["GRO"]: 0.33, SEG["HC"]: 0.29})
PROJECTS = build_projects({SEG["BFF"]: 1520.0, SEG["FHC"]: 1250.0, SEG["BEA"]: 415.0, SEG["GRO"]: 540.0, SEG["HC"]: 590.0})
BUDGET = Budget({2027: 500, 2028: 800, 2029: 1200, 2030: 1700}, {2027: 390, 2028: 560, 2029: 870, 2030: 1200},
                {2027: 1670, 2028: 2735, 2029: 3960, 2030: 5300})


def test_wacc_by_hand():
    w = Wacc(risk_free=0.04, erp=0.05, unlevered_beta=0.8, credit_spread=0.01, marginal_tax=0.25, share_price=10, diluted_shares=80, debt=200)
    beta = 0.8 * (1 + 0.75 * 200 / 800)
    assert w.wacc == pytest.approx(0.8 * (0.04 + beta * 0.05) + 0.2 * 0.05 * 0.75)


@pytest.mark.parametrize("p", PROJECTS, ids=lambda p: p.id)
def test_cash_flow_identities(p):
    f = cash_flows(p, CTX)
    m = measures(p, CTX)
    disc = 1.08 ** np.arange(len(f["fcf"]))
    # NPV = PV(EVA) + PV(value left at the end above book capital)
    residual = (f["terminal"][-1] - f["capital"][-1]) / disc[-1]
    assert m["npv"] == pytest.approx(m["pv_eva"] + residual, abs=1e-8)
    assert npv(m["irr"], f["fcf"] + f["terminal"]) == pytest.approx(0, abs=1e-6)
    if p.type != "bolt-on":  # everything invested is depreciated and working capital comes back
        assert f["capital"][-1] == pytest.approx(0, abs=1e-8)
        assert f["depreciation"].sum() == pytest.approx(p.capex) and f["d_nwc"].sum() == pytest.approx(0, abs=1e-9)


def test_irr_of_a_known_annuity():
    flows = np.array([-1000.0] + [1000 * 0.1 / (1 - 1.1**-5)] * 5)
    assert irr(flows) == pytest.approx(0.10, abs=1e-9)


def _values():
    return np.array([measures(p, CTX)["npv"] for p in PROJECTS])


def test_optimal_portfolio_respects_every_rule_and_beats_ranked_lists():
    v = _values()
    best = o.optimise(PROJECTS, v, CTX.wacc, BUDGET)
    assert o.feasible(PROJECTS, best.starts, BUDGET)
    assert best.starts["P20"] <= o.MANDATORY_BY
    assert not {"P01", "P02"} <= set(best.starts)
    for key in ("irr", "pi", "npv"):
        g = o.greedy(PROJECTS, {p.id: measures(p, CTX)[key] for p in PROJECTS}, v, CTX.wacc, BUDGET)
        assert o.feasible(PROJECTS, g.starts, BUDGET, complete=False) and best.npv >= g.npv - 1e-6


def test_solver_matches_brute_force():
    small = [Project("A", "a", "S1", "capacity", 100, exclusive="x"), Project("B", "b", "S1", "capacity", 60, exclusive="x"),
             Project("C", "c", "S2", "automation", 80), Project("D", "d", "S2", "automation", 90, requires="C"),
             Project("E", "e", "S2", "compliance", 50, mandatory=True), Project("F", "f", "S1", "bolt-on", 200, phase=(1.0,))]
    v = np.array([70.0, 55.0, 5.0, 60.0, -20.0, 40.0])
    b = Budget({2027: 100, 2028: 100, 2029: 90, 2030: 60}, {y: 80 for y in SPEND_YEARS}, {2027: 120, 2028: 190, 2029: 200, 2030: 260})
    best = -np.inf
    for combo in itertools.product([None, *START_YEARS], repeat=len(small)):
        s = {p.id: y for p, y in zip(small, combo) if y}
        if o.feasible(small, s, b):
            best = max(best, o.describe(small, s, v, 0.08).npv)
    assert o.optimise(small, v, 0.08, b).npv == pytest.approx(best)


def test_downside_floor_is_met():
    v = _values()
    scen = np.random.default_rng(1).normal(v, 0.4 * np.abs(v) + 5, size=(120, len(v)))
    safe = o.optimise(PROJECTS, v, CTX.wacc, BUDGET, scen, maximise_downside=True)
    top = o.optimise(PROJECTS, v, CTX.wacc, BUDGET, scen)
    floor = (safe.downside + top.downside) / 2
    mid = o.optimise(PROJECTS, v, CTX.wacc, BUDGET, scen, floor=floor)
    assert mid.downside >= floor - 1e-4 and top.npv + 1e-6 >= mid.npv
    assert safe.downside >= top.downside - 1e-6


def test_cvar():
    assert cvar(np.arange(1, 101), 0.10) == pytest.approx(5.5)


@pytest.mark.skipif(not soffice(), reason="LibreOffice not installed")
def test_workbook_matches_python(tmp_path):
    from openpyxl import load_workbook

    from sca.capital.excel import write_workbook
    from sca.model.recalc import recalculate

    w = Wacc()
    ctx = Context(round(w.wacc, 4), CTX.tax, CTX.ebitda_margin, CTX.nwc_ratio, CTX.acquisition_multiple)
    v = np.array([measures(p, ctx)["npv"] for p in PROJECTS])
    best = o.optimise(PROJECTS, v, ctx.wacc, BUDGET)
    wb = load_workbook(recalculate(write_workbook(PROJECTS, ctx, BUDGET, w, best.starts, tmp_path / "cap.xlsx")), data_only=True)
    s = wb["Summary"]
    assert wb["WACC"]["B17"].value == pytest.approx(ctx.wacc)
    for r, p in enumerate(PROJECTS, 5):
        m = measures(p, ctx)
        for col, k in ((6, "npv"), (7, "irr"), (8, "pi"), (9, "roic_year5"), (10, "eva_year5"), (11, "pv_eva")):
            assert s.cell(r, col).value == pytest.approx(m[k], rel=1e-7, abs=1e-7), (p.id, k)
    assert s.cell(5 + len(PROJECTS), 13).value == pytest.approx(best.npv)
    b = wb["Budget"]
    for k, y in enumerate(SPEND_YEARS):
        assert b.cell(7, 2 + k).value == pytest.approx(best.capex[y]) and b.cell(8, 2 + k).value == pytest.approx(best.acquisitions[y])
        assert b.cell(12, 2 + k).value == "ok"
    for ws in wb:
        assert not [c for row in ws.iter_rows(values_only=True) for c in row if isinstance(c, str) and c.startswith("#")]
