import json

import pandas as pd
import pytest

from sca.config import PROCESSED_DIR, RAW_DIR
from sca.data.quarters import parse_quarter, prior_year_base
from sca.performance import gross_margin as gm
from sca.performance.pvm import DRIVERS, annual_pvm, quarterly_pvm
from sca.performance.segment_margin import cost_bridge, rate_mix
from sca.performance.tracker import track
from sca.performance.variance import variance_table

real = pytest.mark.skipif(not (RAW_DIR / "filings" / "manifest.json").exists() or not (PROCESSED_DIR / "segment_panel.csv").exists(),
                          reason="run `python -m sca download` and `build` first")

TABLE = ("Three Months Ended September 30, 2017 Net Sales % Change Beauty $ 3,138 5 % $ 836 7 % $ 632 7 % Grooming 1,577 (5 )% 414 (22 )% 329 (21 )% "
         "Health Care 1,902 2 % 455 (8 )% 305 (5 )% Fabric & Home Care 5,383 2 % 1,179 4 % 769 6 % "
         "Baby, Feminine & Family Care 4,545 (1 )% 964 (8 )% 630 (10 )% Corporate 108 2 % (97 ) N/A 205 N/A "
         "Total Company $ 16,653 1 % $ 3,751 — % $ 2,870 — % Three Months Ended September 30, 2017 Beauty —% —%")


def test_parse_quarter_table():
    fy, q, rows = parse_quarter(TABLE)
    d = {r["segment"]: r for r in rows}
    assert (fy, q) == (2018, "Q1")
    assert d["Corporate"]["pretax_income"] == -97 and d["Grooming"]["net_sales"] == 1577
    assert sum(r["net_sales"] for s, r in d.items() if s != "Total P&G") == d["Total P&G"]["net_sales"]


def test_gross_margin_components_add_up_to_the_stated_change():
    assert len(gm.BRIDGES) == 17
    for key, (_, _, _, neutral, parts) in gm.BRIDGES.items():
        assert sum(s * gm.bps(p) for _, s, p in parts) == neutral, key


def _toy():
    segs = ["A", "Corporate"]
    q = pd.DataFrame([{"fy": fy, "period": p, "segment": s, "net_sales": v * (1.1 if fy == 2020 else 1), "pretax_income": v * 0.2,
                       "net_income": 0.0, "source": ""} for fy in (2019, 2020) for p in ("Q1", "Q2", "Q3", "Q4")
                      for s, v in zip(segs, (100.0, 10.0))])
    d = pd.DataFrame([{"fy": 2020, "period": p, "segment": "A", "volume": 4, "price": 3, "mix": 1, "fx": 1, "other": 0} for p in ("Q1", "Q2", "Q3", "Q4")])
    return q, d


def test_pvm_steps_reach_actual_sales():
    q, d = _toy()
    a = annual_pvm(quarterly_pvm(q, d)).set_index("segment")
    assert a.loc["A", "volume"] == pytest.approx(16) and a.loc["A", "rounding"] == pytest.approx(4)
    assert a.loc["Corporate", "corporate"] == pytest.approx(4)
    total = a[["base_sales"] + DRIVERS + ["corporate", "rounding"]].sum(axis=1)
    assert (total - a["net_sales"]).abs().max() < 1e-9


def test_variance_splits_add_up():
    b = pd.DataFrame([{"fy": 2020, "metric": m, "initial_low": lo, "initial_high": hi, "actual": a} for m, lo, hi, a in (
        ("all_in_sales_growth", 2, 4, 5), ("organic_sales_growth", 2, 4, 4), ("capex_pct_sales", 4, 5, 5.0), ("core_eps_growth", 5, 5, 4))])
    g = pd.DataFrame({"revenue": [1000e6, 1050e6], "capex": [40e6, 52.5e6]}, index=[2019, 2020])
    r = variance_table(b, pd.Series({2019: 2.0, 2020: 2.08}), g).iloc[0]
    assert r["sales_var"] == pytest.approx(20) and r["sales_var_organic"] == pytest.approx(10)
    assert r["capex_var"] == pytest.approx(r["capex_var_sales"] + r["capex_var_intensity"])
    assert r["core_eps_var"] == pytest.approx(-0.02)


def test_habitat_care_recast_leaves_the_total_unchanged():
    q = pd.DataFrame([{"fy": 2026, "period": "Q1", "segment": s, "net_sales": v, "pretax_income": e, "net_income": n, "source": ""}
                      for s, v, e, n in (("Fabric & Home Care", 7793.0, 2042.0, 1.0), ("Corporate", 242.0, -108.0, 1.0))])
    b = prior_year_base(q, 2027)
    assert b["net_sales"].sum() == q["net_sales"].sum()
    assert b["pretax_income"].sum() == pytest.approx(q["pretax_income"].sum(), abs=1)


def test_tracker_required_growth_closes_the_plan():
    q, _ = _toy()
    q = q[(q["fy"] == 2019) | (q["period"] == "Q1")]
    plan = pd.DataFrame([{"scope": s, "item": i, "fy": 2020, "value": v} for s, sales, e in (("A", 420.0, 84.0), ("Corporate", 40.0, 8.0))
                         for i, v in (("sales", sales), ("ebt", e))])
    t = track(q, plan, 2020).set_index("segment").loc["Group"]
    assert t["ytd_sales"] + t["py_rest_sales"] * (1 + t["required_growth"] / 100) == pytest.approx(t["plan_sales"])


@real
def test_gross_margin_quotes_are_verbatim_and_match_the_10k():
    from sca.data.quarters import quarterly_segments
    from sca.data.releases import text_of

    files = {f["filed"]: f for f in json.loads((RAW_DIR / "filings" / "manifest.json").read_text()) if f["kind"] == "earnings_release"}
    for key, (filed, reported, core, neutral, parts) in gm.BRIDGES.items():
        text = text_of(RAW_DIR / "filings" / files[filed]["accession"] / files[filed]["document"])
        for _, _, phrase in parts:
            assert phrase in text, (key, phrase)
    annual = gm.annual_gross_margin(quarterly_segments()).groupby("fy")["bps"].sum()
    g = pd.read_csv(PROCESSED_DIR / "group_panel.csv").pivot(index="fy", columns="item", values="value")
    reported = ((1 - g["cogs"] / g["revenue"]) * 1e4).diff()
    for fy in annual.index:
        assert annual[fy] == pytest.approx(reported[fy], abs=9), fy


@real
def test_quarters_add_up_to_the_10k_and_margin_identities_hold():
    from sca.data.quarters import quarterly_segments

    q = quarterly_segments()
    s = pd.read_csv(PROCESSED_DIR / "segment_panel.csv")
    for item, col in (("revenue", "net_sales"), ("pretax_income", "pretax_income")):
        a = q[(q["segment"] != "Total P&G") & q["fy"].between(2018, 2026)].groupby(["fy", "segment"])[col].sum()
        b = s[s["item"] == item].set_index(["fy", "segment"])["value"] / 1e6
        assert (a - b.reindex(a.index)).abs().max() <= 1.01
    c = cost_bridge(s)
    assert (c[["cogs_bps", "sga_bps", "other_bps"]].sum(axis=1) - c["change_bps"]).abs().max() < 1e-6
    m = rate_mix(s).groupby("fy")["total_bps"].sum()
    grp = c[c["segment"] == "Group"].set_index("fy")["change_bps"]
    assert (m.reindex(grp.index) - grp).abs().max() < 1e-6
