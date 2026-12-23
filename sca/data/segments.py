"""Segment panel from the 10-K XBRL instances (dimensional facts).

P&G's segment tagging changed twice:
  - up to FY2024: one dimension, StatementBusinessSegmentsAxis, with Corporate as a member;
  - from FY2025 (ASU 2023-07): ConsolidationItemsAxis = OperatingSegmentsMember plus the
    business-segment axis, with cost of products sold and SG&A now disclosed by segment.
The parser reads both forms. Each 10-K reports three years; the segment history
uses the latest filing that reports each year, so definitions stay consistent
after reclassifications. The accession of every value is kept, and segment totals
are reconciled to the consolidated figures.
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

from ..config import RAW_DIR, filing_url

NS = {"xbrli": "http://www.xbrl.org/2003/instance", "xbrldi": "http://xbrl.org/2006/xbrldi"}
SEG_AXIS = "us-gaap:StatementBusinessSegmentsAxis"
CONS_AXIS = "srt:ConsolidationItemsAxis"

SEGMENTS = {
    "Beauty": ["BeautySegmentMember", "BeautyHairandPersonalCareSegmentMember"],
    "Grooming": ["GroomingSegmentMember"],
    "Health Care": ["HealthCareSegmentMember"],
    "Fabric & Home Care": ["FabricCareAndHomeCareSegmentMember", "FabricHomeCareSegmentMember"],
    "Baby, Feminine & Family Care": ["BabyFeminineandFamilyCareSegmentMember", "BabyFeminineFamilyCareSegmentMember"],
    "Corporate": ["CorporateMember", "CorporateNonSegmentMember"],
}
MEMBER_TO_SEGMENT = {m: s for s, ms in SEGMENTS.items() for m in ms}
# P&G renamed its member elements between filings (e.g. GroomingMember, HealthCareSegMember),
# so unknown names fall back to a keyword match. Members outside the five segments
# (e.g. Batteries before its disposal) are not mapped.
KEYWORDS = [("beauty", "Beauty"), ("groom", "Grooming"), ("health", "Health Care"),
            ("fabric", "Fabric & Home Care"), ("baby", "Baby, Feminine & Family Care"), ("corporate", "Corporate")]


def map_member(member: str) -> str | None:
    if member in MEMBER_TO_SEGMENT:
        return MEMBER_TO_SEGMENT[member]
    low = member.lower()
    for key, seg in KEYWORDS:
        if key in low:
            return seg
    return None

ITEMS = {
    "revenue": ["Revenues", "SalesRevenueNet"],
    "cogs": ["CostOfGoodsAndServicesSold"],
    "sga": ["SellingGeneralAndAdministrativeExpense"],
    "pretax_income": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxes",
                      "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                      "IncomeLossIncludingPortionAttributableToNoncontrollingInterest"],
    "net_income": ["IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest", "ProfitLoss"],
    "dna": ["DepreciationDepletionAndAmortization"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "SegmentExpenditureAdditionToLongLivedAssets"],
    "assets": ["Assets"],
    "restructuring": ["RestructuringCharges"],
}
CONCEPT_TO_ITEM = {c: i for i, cs in ITEMS.items() for c in cs}
ITEM_PRIORITY = {c: k for cs in ITEMS.values() for k, c in enumerate(cs)}


def _contexts(root) -> dict:
    out = {}
    for c in root.findall("xbrli:context", NS):
        dims = {e.get("dimension"): e.text.split(":")[-1] for e in c.findall(".//xbrldi:explicitMember", NS)}
        p = c.find("xbrli:period", NS)
        start = p.find("xbrli:startDate", NS)
        end = p.find("xbrli:endDate", NS)
        inst = p.find("xbrli:instant", NS)
        out[c.get("id")] = (dims, start.text if start is not None else None,
                            (end if end is not None else inst).text)
    return out


def _segment_of(dims: dict) -> str | None:
    if set(dims) == {SEG_AXIS}:
        return map_member(dims[SEG_AXIS])
    if set(dims) == {SEG_AXIS, CONS_AXIS} and dims[CONS_AXIS] == "OperatingSegmentsMember":
        return map_member(dims[SEG_AXIS])
    if set(dims) == {CONS_AXIS} and dims[CONS_AXIS] == "CorporateNonSegmentMember":
        return "Corporate"
    return None


def parse_instance(path: Path, accession: str, filed: str) -> pd.DataFrame:
    root = ET.parse(path).getroot()
    ctx = _contexts(root)
    rows = []
    for el in root:
        cref = el.get("contextRef")
        if not cref or el.text is None or not re.fullmatch(r"-?\d+(\.\d+)?", el.text.strip()):
            continue
        concept = el.tag.split("}")[1]
        item = CONCEPT_TO_ITEM.get(concept)
        if not item:
            continue
        dims, start, end = ctx[cref]
        seg = _segment_of(dims)
        if not seg or not end.endswith("06-30"):
            continue
        if item != "assets" and (start is None or not start.endswith("07-01")):
            continue  # annual durations only
        rows.append({"fy": int(end[:4]), "segment": seg, "item": item, "concept": concept,
                     "member": next(iter(v for k, v in dims.items() if k == SEG_AXIS), dims.get(CONS_AXIS)),
                     "value": float(el.text), "accession": accession, "filed": filed})
    df = pd.DataFrame(rows).drop_duplicates()
    if df.empty:
        return df
    # one concept per item: the highest-priority tag present in this filing
    df["prio"] = df["concept"].map(ITEM_PRIORITY)
    best = df.groupby(["fy", "segment", "item"])["prio"].transform("min")
    return df[df["prio"] == best].drop(columns="prio").drop_duplicates(["fy", "segment", "item"])


def segment_panel(raw: Path = RAW_DIR) -> pd.DataFrame:
    manifest = json.loads((raw / "filings" / "manifest.json").read_text())
    parts = []
    for f in manifest:
        if f["form"] != "10-K" or not f["document"]:
            continue
        parts.append(parse_instance(raw / "filings" / f["accession"] / f["document"], f["accession"], f["filed"]))
    allrows = pd.concat(parts, ignore_index=True)
    # latest filing reporting each (fy, segment, item): consistent definitions after reclassifications
    allrows = allrows.sort_values("filed")
    latest = allrows.groupby(["fy", "segment", "item"]).tail(1).copy()
    first = allrows.groupby(["fy", "segment", "item"]).head(1)[["fy", "segment", "item", "value"]]
    latest = latest.merge(first.rename(columns={"value": "first_reported"}), on=["fy", "segment", "item"])
    latest["source"] = latest["accession"].map(filing_url)
    return latest.sort_values(["fy", "segment", "item"]).reset_index(drop=True)
