import numpy as np
import pandas as pd
import pytest

from sca.config import PROCESSED_DIR
from sca.model.plan import SEGMENTS, YEARS, Assumptions, project
from sca.risk import simulate as si
from sca.risk import stress as st
from sca.risk import treasury as tr

real = pytest.mark.skipif(not (PROCESSED_DIR / "perf_quarterly_segments.csv").exists(), reason="run build, plan and perform first")


def toy() -> Assumptions:
    T, each = len(YEARS), lambda v: {s: [v] * len(YEARS) for s in SEGMENTS}
    return Assumptions(volume=each(1.0), price=each(1.0), mix=each(0.5), fx=each(-0.3), acquisitions=each(0.2), ebt_margin=each(0.25),
                       da_ratio={s: 0.03 for s in SEGMENTS}, capex_share={s: 0.2 for s in SEGMENTS}, capex_pct_sales=[5, 4.5, 4.5, 4.5, 4.5],
                       corporate_sales=[900.0] * T, corporate_ebt=[-800.0] * T, corporate_da=[400.0] * T, net_interest=[450.0] * T, tax_rate=0.21, nci_share=0.006,
                       nwc_pct_sales=-2.4, dividend_growth=5.0, buybacks=[5000.0] * T, acquisition_cash=[3900.0, 0, 0, 0, 0], share_price=[174.0] * T,
                       base_sales=dict(zip(SEGMENTS, (16000.0, 6900.0, 12400.0, 30300.0, 20400.0))), base_corporate_sales=900.0,
                       base_net_debt=24000.0, base_dividends=10200.0, base_shares=2420.0, base_net_income=16000.0, base_eps=6.6)


def test_zero_shocks_reproduce_the_plan():
    a = toy()
    p = project(a)
    g = p[p["scope"] == "Group"].pivot(index="item", columns="fy", values="value")
    r = si.run(a, si.zero())
    for mine, plan in (("sales", "sales"), ("ebt", "ebt"), ("ebitda", "ebitda"), ("net_income", "net_income_attrib"), ("fcf", "fcf"),
                       ("dividends", "dividends"), ("net_debt", "net_debt"), ("leverage", "net_debt_to_ebitda"), ("eps", "eps"), ("capex", "capex")):
        np.testing.assert_allclose(r[mine][0], g.loc[plan, YEARS].to_numpy(dtype=float), rtol=1e-12, err_msg=mine)


def test_cash_and_debt_reconcile_under_shocks():
    a = toy()
    s = si.zero(3)
    s.margin[:] = np.array([-3.0, 0.0, 2.0])[:, None, None]
    s.growth["volume"][0] = -4.0
    extra = np.array([1000.0, 1500, 1500, 1500, 1500])
    r = si.run(a, s, extra_debt=extra)
    flows = r["dividends"] + np.array(a.buybacks) + np.array(a.acquisition_cash) - r["fcf"]
    np.testing.assert_allclose(r["net_debt"][:, -1], a.base_net_debt + flows.sum(axis=1) + extra[-1])
    assert r["leverage"][0, -1] > r["leverage"][1, -1] > r["leverage"][2, -1]


def test_drawn_shocks_have_the_fitted_size_and_persistence():
    k = len(SEGMENTS)
    m = si.ShockModel(np.linspace(1, 3, 5 * k), 0.8 * np.eye(5 * k) + 0.2, 0.5, 0.4, 300.0)
    s = si.draw(m, 40_000)
    v = s.growth["volume"]
    np.testing.assert_allclose(v[:, 0].std(axis=0), m.sd[:k], rtol=0.03)
    np.testing.assert_allclose(v[:, 4].std(axis=0), m.sd[:k], rtol=0.03)  # stationary
    assert np.corrcoef(v[:, 2, 0], v[:, 3, 0])[0, 1] == pytest.approx(0.5, abs=0.02)
    assert np.corrcoef(s.growth["fx"][:, 1, 0], s.growth["fx"][:, 2, 0])[0, 1] == pytest.approx(0, abs=0.02)
    assert np.corrcoef(v[:, 0, 0], s.margin[:, 0, 1])[0, 1] == pytest.approx(0.2, abs=0.02)
    assert s.corporate.std() == pytest.approx(300, rel=0.02)


def test_reverse_stress_lands_on_the_limit():
    a = toy()
    loss = st.reverse(a, "leverage", 1.8)
    s = si.zero()
    s.margin[:] = -loss
    assert si.run(a, s)["leverage"].max() == pytest.approx(1.8, abs=1e-6)
    cover = st.reverse(a, "dividend_cover", 1.0)
    s.margin[:] = -cover
    r = si.run(a, s)
    assert (r["fcf"] / r["dividends"]).min() == pytest.approx(1.0, abs=1e-6)


def test_refinancing_and_liquidity_arithmetic():
    f = tr.refinancing(0.053)
    assert f["extra_interest"].iloc[0] == pytest.approx(6457 / 2 * 0.02)
    assert f["extra_interest"].iloc[1] == pytest.approx((6457 + 2123 / 2) * 0.02)
    a = toy()
    r = si.run(a, si.zero())
    q = tr.liquidity(a, {"plan": r}).iloc[0]
    assert q["surplus"] == pytest.approx(9942 + r["fcf"][0, 0] + 8000 - 6457 - 4837 - r["dividends"][0, 0] - 5000 - 3900)
    assert tr.rating_proxy(100, 10) == (10, "AAA") and tr.rating_proxy(35, 10)[1] == "A-"


def test_paying_with_lower_buybacks_keeps_planned_debt():
    a = toy()
    mix = tr.financing_mix(a, 2400, 0.057).set_index("financing")
    base = si.run(a, si.zero())["leverage"][0, 0]
    assert mix.loc["lower buybacks", "leverage_fy2027"] == pytest.approx(base, abs=0.003)
    assert mix.loc["new debt", "leverage_fy2027"] > mix.loc["half and half", "leverage_fy2027"] > mix.loc["lower buybacks", "leverage_fy2027"]


@real
def test_simulated_growth_is_in_line_with_guidance_misses():
    from sca.model.calibrate import base_case

    read = lambda n: pd.read_csv(PROCESSED_DIR / n)
    m = si.fit(read("sales_drivers.csv"), read("perf_quarterly_segments.csv"), read("segment_panel.csv"))
    assert np.linalg.eigvalsh(m.corr).min() > 0 and 0 < m.rho_growth < 1 and 0 < m.rho_margin < 1
    sd = si.run(base_case(), si.draw(m, 4000))["organic"][:, 0].std()
    b = read("budget_vs_actual.csv").query("metric == 'organic_sales_growth'").dropna(subset=["actual"])
    miss = np.sqrt(((b["actual"] - (b["initial_low"] + b["initial_high"]) / 2) ** 2).mean())
    assert 0.7 < sd / miss < 1.4


def test_ebitda_is_before_all_interest():
    """EBITDA = pre-tax earnings + net interest + D&A, and paying for something with debt must not change it."""
    a = toy()
    g = project(a).query("scope == 'Group'").pivot(index="item", columns="fy", values="value")
    assert np.allclose(g.loc["ebitda", YEARS], g.loc["ebt", YEARS] + g.loc["da", YEARS] + np.array(a.net_interest))
    base = si.run(a, si.zero(), debt_rate=0.05)
    more = si.run(a, si.zero(), debt_rate=0.05, extra_debt=np.full(len(YEARS), 1000.0))
    assert (more["ebt"][:, 1:] < base["ebt"][:, 1:]).all()
    assert np.allclose(more["ebitda"], base["ebitda"])


def test_break_even_wacc_is_where_npv_is_zero():
    import dataclasses

    from sca.capital.evaluate import Context, measures
    from sca.capital.projects import build_projects
    from sca.risk.triggers import break_even_wacc

    p = next(x for x in build_projects({s: 500.0 for s in SEGMENTS}) if x.id == "P12")
    ctx = Context(wacc=0.0832, tax=0.21, ebitda_margin={s: 0.27 for s in SEGMENTS}, nwc_ratio=0.09, acquisition_multiple=3.36)
    r = break_even_wacc(p, ctx)
    assert abs(measures(p, dataclasses.replace(ctx, wacc=r))["npv"]) < 1e-3
    assert measures(p, dataclasses.replace(ctx, wacc=r + 0.005))["npv"] < 0
