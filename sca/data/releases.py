"""Earnings releases (8-K exhibit 99.1): net-sales drivers by segment.

Every quarterly release has a table splitting the change in net sales into
volume, foreign exchange, price, mix and other (acquisitions/divestitures and
rounding), plus organic volume and organic sales. Fourth-quarter releases add
a fiscal-year table. Values are percentage points; "—%" is zero.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from ..config import RAW_DIR, filing_url

SEGMENT_ROWS = {  # row label in the release -> canonical segment
    "Beauty, Hair and Personal Care": "Beauty", "Beauty": "Beauty", "Grooming": "Grooming",
    "Health Care": "Health Care", "Fabric & Home Care": "Fabric & Home Care",
    "Fabric Care and Home Care": "Fabric & Home Care", "Baby, Feminine & Family Care": "Baby, Feminine & Family Care",
    "Baby, Feminine and Family Care": "Baby, Feminine & Family Care", "Total P&G": "Total P&G",
}
COLUMNS = ["volume", "fx", "price", "mix", "other", "net_sales", "organic_volume", "organic_sales"]
PCT = r"(\(?-?\d+(?:\.\d+)?\)?%|—%|-%)"
QUARTER_OF_START_MONTH = {"jul": 1, "oct": 2, "jan": 3, "apr": 4}
LABEL_RE = re.compile(r"\b(Jul|Oct|Jan|Apr)[a-z]*\.?\s*-\s*[A-Z][a-z]*\.?(?:\s+(\d{4}))?"
                      r"|Fiscal(?: Year)?\s+(\d{4})|Twelve Months Ended June 30,?\s*(\d{4})")


def text_of(path: Path) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(Path(path).read_bytes(), "lxml")
    t = soup.get_text(" ", strip=True)
    t = t.replace("\xa0", " ").replace("–", "-").replace("‑", "-")
    return re.sub(r"\s+", " ", t)


def _pct(tok: str) -> float:
    if tok in ("—%", "-%"):
        return 0.0
    neg = tok.startswith("(")
    return -float(tok.strip("()%")) if neg else float(tok.strip("%"))


def _period_label(text: str, pos: int) -> str:
    window = text[max(0, pos - 400):pos]
    labels = [m.group(0) for m in LABEL_RE.finditer(window)]
    return labels[-1] if labels else ""


def parse_drivers(text: str) -> list[dict]:
    """All driver tables in a release: one dict per (period label, segment)."""
    rows = []
    names = sorted(SEGMENT_ROWS, key=len, reverse=True)
    row_re = re.compile("(" + "|".join(re.escape(s) for s in names) + r")\s+" + r"\s+".join([PCT] * 8))
    for m in row_re.finditer(text):
        label = _period_label(text, m.start())
        rec = {"label": label, "segment": SEGMENT_ROWS[m.group(1)], "row_label": m.group(1)}
        rec.update({c: _pct(m.group(i + 2)) for i, c in enumerate(COLUMNS)})
        rows.append(rec)
    # a label applies to the rows of its table: carry it forward within each block of six rows
    cur = ""
    for r in rows:
        if r["label"]:
            cur = r["label"]
        r["label"] = r["label"] or cur
    return rows


def fiscal_period(label: str, filed: str) -> tuple[int, str]:
    """('April - June 2016', …) -> (2016, 'Q4'); ('Fiscal Year 2026', …) -> (2026, 'FY')."""
    m = LABEL_RE.fullmatch(label)
    if m and m.group(1):
        q = QUARTER_OF_START_MONTH[m.group(1).lower()]
        # calendar year of the quarter; when the label omits it, the quarter ended just before filing
        year = int(m.group(2)) if m.group(2) else int(filed[:4]) - (1 if q == 2 else 0)
        return (year + 1 if q in (1, 2) else year), f"Q{q}"
    if m:
        return int(m.group(3) or m.group(4)), "FY"
    raise ValueError(f"unrecognised period label {label!r} (filed {filed})")


def drivers_panel(raw: Path = RAW_DIR) -> pd.DataFrame:
    manifest = json.loads((raw / "filings" / "manifest.json").read_text())
    out = []
    for f in manifest:
        if f["kind"] != "earnings_release" or not f["document"]:
            continue
        text = text_of(raw / "filings" / f["accession"] / f["document"])
        for r in parse_drivers(text):
            fy, period = fiscal_period(r["label"], f["filed"])
            out.append(r | {"fy": fy, "period": period, "accession": f["accession"], "filed": f["filed"],
                            "source": filing_url(f["accession"], f["document"])})
    df = pd.DataFrame(out)
    # the same table can appear twice in a release (summary and detail): keep one
    return df.drop_duplicates(["fy", "period", "segment"] + COLUMNS).reset_index(drop=True)
