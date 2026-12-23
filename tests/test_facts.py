"""Group panel: tag fallbacks, as-first-reported rule, derivations and accounting identities."""
from pathlib import Path

import pytest

from sca.config import RAW_DIR, cik10
from sca.data.facts import group_panel, load_companyfacts, wide

REAL = RAW_DIR / f"companyfacts_CIK{cik10()}.json"


def _fact(val, fy, end, start=None, form="10-K", accn="0000000000-00-000001"):
    d = {"val": val, "fy": fy, "end": end, "form": form, "accn": accn, "filed": f"{fy}-08-05", "fp": "FY"}
    if start:
        d["start"] = start
    return d


def _facts(**concepts):
    return {"facts": {"us-gaap": {k: {"units": {"USD": v}} for k, v in concepts.items()}}}


def test_fallback_concept_and_first_reported_rule():
    facts = _facts(
        SalesRevenueNet=[_fact(100, 2017, "2017-06-30", "2016-07-01")],
        Revenues=[
            _fact(200, 2018, "2018-06-30", "2017-07-01"),
            # restated in the next year's 10-K: must not replace the first-reported value
            _fact(190, 2019, "2018-06-30", "2017-07-01"),
            # a quarter inside the year: must be ignored
            _fact(50, 2018, "2018-06-30", "2018-04-01", form="10-K"),
        ],
    )
    w = wide(group_panel(facts, 2017, 2018))
    assert w.loc[2017, "revenue"] == 100  # older tag used when the preferred one is absent
    assert w.loc[2018, "revenue"] == 200


def test_instant_items_ignore_durations():
    facts = _facts(Assets=[_fact(5, 2020, "2020-06-30", "2019-07-01"), _fact(9, 2020, "2020-06-30")])
    assert wide(group_panel(facts, 2020, 2020)).loc[2020, "total_assets"] == 9


def test_pretax_derivation_is_flagged():
    facts = _facts(
        ProfitLoss=[_fact(80, 2021, "2021-06-30", "2020-07-01")],
        IncomeTaxExpenseBenefit=[_fact(20, 2021, "2021-06-30", "2020-07-01")],
    )
    p = group_panel(facts, 2021, 2021)
    row = p[p["item"] == "pretax_income"].iloc[0]
    assert row["value"] == 100 and "income tax" in row["derived"]


@pytest.fixture(scope="module")
def w():
    return wide(group_panel(load_companyfacts(REAL))) / 1e6


@pytest.mark.skipif(not REAL.exists(), reason="run `python -m sca download` first")
class TestRealData:
    def test_every_year_has_core_items(self, w):
        core = ["revenue", "operating_income", "pretax_income", "income_tax", "net_income", "capex", "dna",
                "cfo", "dividends_paid", "buybacks", "total_assets", "equity_total", "debt_current", "debt_noncurrent"]
        assert not w[core].isna().any().any()

    def test_income_identity(self, w):
        # pretax - tax + discontinued operations = net income including non-controlling interests
        disc = w["discontinued_ops"].fillna(0)
        gap = (w["pretax_income"] - w["income_tax"] + disc - w["net_income_incl_nci"]).abs()
        assert (gap <= 1).all(), gap[gap > 1]

    def test_known_values_fy2026(self, w):
        # P&G FY2026 10-K: net sales $87,032m, operating income $19,748m, capital expenditures $4,409m
        assert round(w.loc[2026, "revenue"]) == 87032
        assert round(w.loc[2026, "operating_income"]) == 19748
        assert round(w.loc[2026, "capex"]) == 4409
