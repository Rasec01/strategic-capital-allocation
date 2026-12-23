"""Plan: accounting identities, Python = Excel, and the base case against FY2027 guidance."""
from pathlib import Path

import pytest

from sca.config import PROCESSED_DIR
from sca.model.plan import BASE, SEGMENTS, YEARS, Assumptions, project, wide
from sca.model.recalc import soffice

N = len(YEARS)


def toy() -> Assumptions:
    a = Assumptions()
    for k, s in enumerate(SEGMENTS):
        a.volume[s] = [1.0 + k / 10] * N
        a.price[s] = [2.0] * N
        a.mix[s] = [0.5] * N
        a.fx[s] = [-1.0] + [0.0] * (N - 1)
        a.acquisitions[s] = [0.0] * N
        a.ebt_margin[s] = [0.20 + k / 100] * N
        a.da_ratio[s] = 0.03
        a.capex_share[s] = 0.2
        a.base_sales[s] = 10_000.0 + 1_000 * k
    a.capex_pct_sales = [5.0] * N
    a.corporate_sales = [500.0] * N
    a.corporate_ebt = [-800.0] * N
    a.corporate_da = [300.0] * N
    a.net_interest = [400.0] * N
    a.tax_rate, a.nci_share, a.nwc_pct_sales, a.dividend_growth = 0.21, 0.01, -2.0, 5.0
    a.buybacks = [5_000.0] * N
    a.acquisition_cash = [3_900.0] + [0.0] * (N - 1)
    a.share_price = [150.0] * N
    a.base_corporate_sales, a.base_net_debt, a.base_dividends = 500.0, 24_000.0, 10_000.0
    a.base_shares, a.base_net_income, a.base_eps = 2_400.0, 12_000.0, 5.0
    a.sources = {"toy": "test fixture"}
    return a


def test_identities():
    a = toy()
    w = wide(project(a))
    for fy in YEARS:
        segs = sum(w.loc[(s, "sales"), fy] for s in SEGMENTS)
        assert w.loc[("Group", "sales"), fy] == pytest.approx(segs + a.corporate_sales[0])
        g = w.xs("Group")[fy]
        assert g["fcf"] == pytest.approx(g["cfo"] - g["capex"])
        prev_nd = w.loc[("Group", "net_debt"), fy - 1]
        assert g["net_debt"] == pytest.approx(prev_nd + g["dividends"] + g["buybacks"] + g["acquisitions"] - g["fcf"])
        assert sum(w.loc[(s, "capex"), fy] for s in SEGMENTS) == pytest.approx(g["capex"])
    # first-year growth = organic + fx for the first segment: 1.0 + 2.0 + 0.5 - 1.0 = 2.5%
    assert w.loc[(SEGMENTS[0], "sales"), YEARS[0]] == pytest.approx(10_000 * 1.025)


@pytest.mark.skipif(not soffice(), reason="LibreOffice not installed")
def test_excel_matches_python(tmp_path):
    import openpyxl

    from sca.model.excel import write_workbook
    from sca.model.recalc import recalculate

    a = toy()
    wb = openpyxl.load_workbook(recalculate(write_workbook(a, tmp_path / "plan.xlsx")), data_only=True)
    ws = wb["Plan"]
    w = wide(project(a))
    start = next(i for i in range(1, ws.max_row + 1) if ws.cell(i, 2).value == "Group ($m)")
    labels = {"Net sales": "sales", "Pre-tax earnings": "ebt", "Operating cash flow": "cfo", "Free cash flow": "fcf",
              "Net debt": "net_debt", "Diluted EPS ($, average shares)": "eps", "Dividends": "dividends",
              "Diluted shares (m, year end)": "diluted_shares", "Capital spending": "capex"}
    seen = set()
    for i in range(start, ws.max_row + 1):
        label = ws.cell(i, 2).value
        if label in labels:
            seen.add(label)
            for j, fy in enumerate(YEARS):
                assert ws.cell(i, 4 + j).value == pytest.approx(w.loc[("Group", labels[label]), fy], rel=1e-9), (label, fy)
    assert seen == set(labels)
    checks = {r[1]: r[2] for r in wb["Checks"].iter_rows(min_row=2, values_only=True) if r[1]}
    assert checks["Capital spending (% of sales)"] == pytest.approx(5.0)


@pytest.mark.skipif(not (PROCESSED_DIR / "segment_panel.csv").exists(), reason="run `python -m sca build` first")
def test_base_case_meets_fy2027_guidance():
    from sca.model.calibrate import base_case

    a = base_case()
    w = wide(project(a))
    g = w.xs("Group")
    base = sum(a.base_sales.values())
    organic = sum(w.loc[(s, "organic_growth"), 2027] * a.base_sales[s] for s in SEGMENTS) / base
    assert organic == pytest.approx(2.0)  # midpoint of 1–3%
    assert 2 <= g.loc["sales_growth", 2027] <= 4  # all-in 2–4% including Thorne
    assert 1 <= (g.loc["eps", 2027] / g.loc["eps", BASE] - 1) * 100 <= 5  # diluted EPS growth 1–5%
    assert g.loc["capex_pct_sales", 2027] == pytest.approx(5.0)
    assert g.loc["net_debt_to_ebitda", 2027] < 1.5
