"""Segments, sales drivers and guidance: parser unit tests plus checks on the real filings."""
import json
from pathlib import Path

import pandas as pd
import pytest

from sca.config import RAW_DIR
from sca.data.guidance import parse_actuals, parse_range
from sca.data.releases import fiscal_period, parse_drivers
from sca.data.segments import map_member, parse_instance

HAVE_FILINGS = (RAW_DIR / "filings" / "manifest.json").exists()
real = pytest.mark.skipif(not HAVE_FILINGS, reason="run `python -m sca download` first")


# ---------------------------------------------------------------- segments

INSTANCE = """<?xml version="1.0"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
 xmlns:us-gaap="http://fasb.org/us-gaap/2024" xmlns:pg="http://pg.com/2024">
 <xbrli:context id="old"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier><xbrli:segment>
  <xbrldi:explicitMember dimension="us-gaap:StatementBusinessSegmentsAxis">pg:GroomingMember</xbrldi:explicitMember>
 </xbrli:segment></xbrli:entity><xbrli:period><xbrli:startDate>2021-07-01</xbrli:startDate><xbrli:endDate>2022-06-30</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="new"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier><xbrli:segment>
  <xbrldi:explicitMember dimension="srt:ConsolidationItemsAxis">us-gaap:OperatingSegmentsMember</xbrldi:explicitMember>
  <xbrldi:explicitMember dimension="us-gaap:StatementBusinessSegmentsAxis">pg:BeautySegmentMember</xbrldi:explicitMember>
 </xbrli:segment></xbrli:entity><xbrli:period><xbrli:startDate>2024-07-01</xbrli:startDate><xbrli:endDate>2025-06-30</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="corp"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier><xbrli:segment>
  <xbrldi:explicitMember dimension="srt:ConsolidationItemsAxis">us-gaap:CorporateNonSegmentMember</xbrldi:explicitMember>
 </xbrli:segment></xbrli:entity><xbrli:period><xbrli:startDate>2024-07-01</xbrli:startDate><xbrli:endDate>2025-06-30</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="q"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier><xbrli:segment>
  <xbrldi:explicitMember dimension="us-gaap:StatementBusinessSegmentsAxis">pg:GroomingMember</xbrldi:explicitMember>
 </xbrli:segment></xbrli:entity><xbrli:period><xbrli:startDate>2022-04-01</xbrli:startDate><xbrli:endDate>2022-06-30</xbrli:endDate></xbrli:period></xbrli:context>
 <us-gaap:Revenues contextRef="old" unitRef="usd" decimals="-6">6587000000</us-gaap:Revenues>
 <us-gaap:Revenues contextRef="q" unitRef="usd" decimals="-6">1600000000</us-gaap:Revenues>
 <us-gaap:Revenues contextRef="new" unitRef="usd" decimals="-6">14964000000</us-gaap:Revenues>
 <us-gaap:SegmentExpenditureAdditionToLongLivedAssets contextRef="new" unitRef="usd" decimals="-6">328000000</us-gaap:SegmentExpenditureAdditionToLongLivedAssets>
 <us-gaap:Revenues contextRef="corp" unitRef="usd" decimals="-6">794000000</us-gaap:Revenues>
</xbrli:xbrl>"""


def test_member_mapping_handles_renamed_elements():
    assert map_member("GroomingMember") == "Grooming"
    assert map_member("HealthCareSegMember") == "Health Care"
    assert map_member("FabricCareAndHomeCareSegmentMember") == "Fabric & Home Care"
    assert map_member("BatteriesMember") is None


def test_parse_instance_old_and_new_tagging(tmp_path):
    p = tmp_path / "x.xml"
    p.write_text(INSTANCE)
    df = parse_instance(p, "acc", "2025-08-04").set_index(["fy", "segment", "item"])["value"]
    assert df[(2022, "Grooming", "revenue")] == 6587e6  # annual value; the quarter is ignored
    assert df[(2025, "Beauty", "revenue")] == 14964e6
    assert df[(2025, "Beauty", "capex")] == 328e6
    assert df[(2025, "Corporate", "revenue")] == 794e6


@real
def test_segments_reconcile_to_consolidated():
    from sca.config import cik10
    from sca.data.facts import group_panel, load_companyfacts, wide
    from sca.data.segments import segment_panel

    s = segment_panel()
    g = wide(group_panel(load_companyfacts(RAW_DIR / f"companyfacts_CIK{cik10()}.json")))
    tot = s.pivot_table(index="fy", columns="item", values="value", aggfunc="sum")
    for seg_item, grp_item in [("revenue", "revenue"), ("pretax_income", "pretax_income"), ("capex", "capex"), ("dna", "dna")]:
        gap = (tot[seg_item] - g[grp_item]).loc[2016:2026].abs() / 1e6
        assert (gap <= 1.5).all(), (seg_item, gap[gap > 1.5])


# ---------------------------------------------------------------- sales drivers

def test_parse_drivers_old_and_new_formats():
    old = ("January - March Net Sales Drivers Volume Foreign Exchange Price Mix Other* Net Sales Organic Volume Organic Sales "
           "Beauty, Hair and Personal Care -5% -8% 2% -1% 1% -11% -4% -3% Total P&G -2% -8% 2% 1% -1% -8% -2% 1%")
    new = ("July - September 2026 Volume Foreign Exchange Price Mix A&D (2) Net Sales Organic Volume Organic Sales "
           "Net Sales Drivers (1) Grooming (0.4)% (0.4)% 3.5% 1.5% (0.1)% 4.0% (0.4)% 4.5%")
    r_old = parse_drivers(old)
    assert r_old[0]["segment"] == "Beauty" and r_old[0]["fx"] == -8 and r_old[1]["segment"] == "Total P&G"
    assert fiscal_period(r_old[0]["label"], "2015-04-23") == (2015, "Q3")
    r_new = parse_drivers(new)[0]
    assert r_new["volume"] == -0.4 and r_new["price"] == 3.5 and r_new["organic_sales"] == 4.5
    assert fiscal_period(r_new["label"], "2026-10-22") == (2027, "Q1")
    assert fiscal_period("October - December 2025", "2026-01-22") == (2026, "Q2")


@real
def test_drivers_complete_and_add_up():
    from sca.data.releases import drivers_panel

    d = drivers_panel()
    q = d[(d["period"] != "FY") & d["fy"].between(2016, 2026)]
    assert q.groupby(["fy", "period"]).size().eq(6).all() and len(q) == 11 * 4 * 6
    resid = (q[["volume", "fx", "price", "mix", "other"]].sum(axis=1) - q["net_sales"]).abs()
    assert resid.max() <= 0.11  # rounding only


# ---------------------------------------------------------------- guidance

@pytest.mark.parametrize("text,expected", [
    ("in the range of two to four percent", (2, 4)),
    ("in the range of in-line to up four percent", (0, 4)),
    ("in the range of down one percent to up one percent", (-1, 1)),
    ("to be down one percent to in-line with the prior fiscal year", (-1, 0)),
    ("in the range of 10% to 12%", (10, 12)),
    ("in the range of four and a half to five and a half percent", (4.5, 5.5)),
    ("of approximately 2% for fiscal 2017", (2, 2)),
    ("to approximately six percent versus the prior fiscal year from a prior growth range of four to five percent", (6, 6)),
    ("of mid-single digits versus fiscal 2016", (4, 6)),
    ("of in-line to up low-single digits", (0, 3)),
])
def test_parse_range(text, expected):
    lo, hi, _ = parse_range(text)
    assert (lo, hi) == expected


def test_parse_actuals_headline():
    t = ("P&G ANNOUNCES FOURTH QUARTER AND FISCAL YEAR 2026 RESULTS Q4 ’26: Net Sales +2%; Organic Sales 0%; "
         "FY ’26: Net Sales +3%; Organic Sales +1%; Diluted EPS +2%; Core EPS +1% CINCINNATI, July 29, 2026 "
         "Fiscal Year 2026 Results The Company generated operating cash flow of $19.6 billion. Adjusted free cash flow productivity was 100%, which is calculated as shown.")
    a = parse_actuals(t, 2026)
    assert a["organic_sales_growth"]["value"] == 1 and a["all_in_sales_growth"]["value"] == 3
    assert a["core_eps_growth"]["value"] == 1 and a["fcf_productivity"]["value"] == 100


@real
def test_register_quotes_are_verbatim_and_parse():
    from sca.data.register import load_register
    from sca.data.releases import text_of

    reg = load_register()
    manifest = {f["accession"]: f for f in json.loads((RAW_DIR / "filings" / "manifest.json").read_text())}
    texts = {}
    for _, r in reg.iterrows():
        f = manifest[r["accession"]]
        if r["accession"] not in texts:
            texts[r["accession"]] = text_of(RAW_DIR / "filings" / r["accession"] / f["document"])
        assert r["quote"] in texts[r["accession"]], r["quote"][:80]
        if not r["override_reason"]:
            lo, hi, _ = parse_range(r["quote"])
            assert (lo, hi) == (r["low"], r["high"]), (r["target_fy"], r["stage"], r["metric"])
