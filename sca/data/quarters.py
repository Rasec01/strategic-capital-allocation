"""Quarterly segment results from the earnings releases: net sales, pre-tax and net earnings in $m.

The "Consolidated Earnings Information" table gives each quarter's dollars by
segment. Prior-year dollars come from the release filed a year earlier, so a
driver percentage can be applied to the exact base it refers to.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from ..config import RAW_DIR, filing_url
from .releases import SEGMENT_ROWS, text_of

ROWS = SEGMENT_ROWS | {"Corporate": "Corporate", "Total Company": "Total P&G", "Total P&G": "Total P&G",
                       "TOTAL COMPANY": "Total P&G", "TOTAL": "Total P&G"}
_NUM = r"\$?\s*(\(\d[\d,]*\s*\)|\d[\d,]*|—|-)"
_CHG = r"(?:\(?-?\d[\d,]*(?:\.\d+)?\s*\)?\s*%|—\s*%|-\s*%|N/A|NA)"
ROW_RE = re.compile("(" + "|".join(re.escape(s) for s in sorted(ROWS, key=len, reverse=True)) + r")\s+"
                    + r"\s+".join([_NUM + r"\s+" + _CHG] * 3))
END_MONTH = {"September": 1, "December": 2, "March": 3, "June": 4}


# Q1 FY2027 moved Habitat Care from Corporate to Fabric & Home Care and recast the prior-year quarter.
# Only that quarter has been recast publicly, so FY2026 full-year figures keep the old basis.
RECAST_SOURCE = "https://www.sec.gov/Archives/edgar/data/80424/000008042426000256/pg-20260930.htm"
RECAST = {  # (fy, quarter, segment) -> net sales, pre-tax income, net income on the new basis ($m)
    (2026, "Q1", "Fabric & Home Care"): (7870.0, 2008.0, 1553.0),
    (2026, "Q1", "Corporate"): (165.0, -75.0, 61.0),
}


def _num(tok: str) -> float:
    if tok in ("—", "-"):
        return 0.0
    v = float(tok.strip("() ").replace(",", ""))
    return -v if tok.startswith("(") else v


def parse_quarter(text: str) -> tuple[int, str, list[dict]]:
    """First three-month segment table of a release -> (fiscal year, quarter, rows)."""
    for head in re.finditer(r"Three Months Ended\s+(September|December|March|June)\s+3[01],?\s+(\d{4})", text):
        block = text[head.end():head.end() + 1400]
        # stop at the next period heading, so a twelve-month table is never read as a quarter
        stop = re.search(r"(Three|Six|Nine|Twelve) Months Ended", block)
        rows = {}
        for m in ROW_RE.finditer(block[:stop.start()] if stop else block):
            rows.setdefault(ROWS[m.group(1)], {"segment": ROWS[m.group(1)], "net_sales": _num(m.group(2)),
                                               "pretax_income": _num(m.group(3)), "net_income": _num(m.group(4))})
        if len(rows) == 7:
            q, year = END_MONTH[head.group(1)], int(head.group(2))
            return (year + 1 if q <= 2 else year), f"Q{q}", list(rows.values())
    raise ValueError("no quarterly segment table found")


def quarterly_segments(raw: Path = RAW_DIR) -> pd.DataFrame:
    manifest = json.loads((raw / "filings" / "manifest.json").read_text())
    out = []
    for f in manifest:
        if f["kind"] != "earnings_release" or not f["document"] or f["filed"] < "2017-07-01":
            continue
        fy, q, rows = parse_quarter(text_of(raw / "filings" / f["accession"] / f["document"]))
        out += [r | {"fy": fy, "period": q, "accession": f["accession"], "filed": f["filed"],
                     "source": filing_url(f["accession"], f["document"])} for r in rows]
    return pd.DataFrame(out)


def prior_year_base(q: pd.DataFrame, fy: int) -> pd.DataFrame:
    """Prior-year quarters on the basis used in `fy` (recast where P&G recast them)."""
    base = q[q["fy"] == fy - 1].copy()
    if fy == 2027:
        for (y, per, seg), vals in RECAST.items():
            hit = (base["fy"] == y) & (base["period"] == per) & (base["segment"] == seg)
            base.loc[hit, ["net_sales", "pretax_income", "net_income"]] = vals
            base.loc[hit, "source"] = RECAST_SOURCE
    return base
