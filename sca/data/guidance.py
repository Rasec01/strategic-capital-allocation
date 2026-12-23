"""Fiscal-year guidance from the earnings releases, with the exact sentence quoted.

P&G states guidance in prose ("in the range of two to four percent",
"in-line to three percent", "mid-single digits"). For each release this module
finds the sentence for each metric, turns it into a numeric range and keeps the
quote, so every budget figure can be checked against its source.

Qualitative ranges are mapped with an explicit, documented convention:
  low single digits 1–3%, mid 4–6%, high 7–9%, "in-line" or "flat" 0%.
Those rows are flagged method = "qualitative".
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from ..config import RAW_DIR, filing_url
from .releases import text_of

WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
         "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "half": 0.5,
         "in-line": 0, "in line": 0, "flat": 0, "neutral": 0}
QUAL = {"low": (1, 3), "mid": (4, 6), "high": (7, 9)}

METRICS = {
    "organic_sales_growth": r"organic sales growth|organic sales to (?:grow|increase|be)|organic sales",
    "all_in_sales_growth": r"all-in (?:and organic )?sales|net sales growth",
    "core_eps_growth": r"core (?:net )?(?:earnings per share|EPS)(?: growth)?",
    "diluted_eps_growth": r"diluted net earnings per share growth|GAAP (?:diluted )?(?:earnings per share|EPS)",
    "capex_pct_sales": r"capital spending|capital expenditures",
    "fcf_productivity": r"free cash flow productivity",
}

NUM = r"(?:-?\d+(?:\.\d+)?|" + "|".join(sorted(map(re.escape, WORDS), key=len, reverse=True)) + r")"


def _num(tok: str) -> float:
    tok = tok.lower().strip()
    return float(WORDS[tok]) if tok in WORDS else float(tok)


def parse_range(sentence: str) -> tuple[float, float, str] | None:
    s = sentence.lower().replace("–", "-").replace("percent", "%").replace(" %", "%")
    s = re.sub(r"\b(\w+) and a half\b", lambda m: str(_num(m.group(1)) + 0.5) if m.group(1) in WORDS or m.group(1).isdigit() else m.group(0), s)
    s = re.sub(r"to (?:be )?(?:approximately )?in-line", "to 0%", s)
    # a revision quotes the old range after "from a prior ...": only the new figure counts
    s = re.split(r",? from (?:a |the )?prior", s)[0]
    # "down one percent to up one percent", "range of 10% to 12%", "two to four %", "in-line to three %"
    m = re.search(rf"(down |negative |minus )?({NUM})%?\s*(?:to|-)\s*(up |down )?({NUM})%", s)
    if m:
        lo, hi = _num(m.group(2)), _num(m.group(4))
        if m.group(1):
            lo = -lo
        if m.group(3) and m.group(3).strip() == "down":
            hi = -hi
        return min(lo, hi), max(lo, hi), "numeric"
    m = re.search(rf"(?:about|approximately|around|roughly)\s+({NUM})%", s)
    if m:
        v = _num(m.group(1))
        return v, v, "numeric"
    m = re.search(r"(in-line|flat)?\s*(?:to )?(up |down )?(low|mid|high)(?:-to-|\s*to\s*)?(low|mid|high)?[- ]single[- ]digit", s)
    if m:
        lo = 0 if m.group(1) else QUAL[m.group(3)][0]
        hi = QUAL[m.group(4) or m.group(3)][1]
        down = (m.group(2) or "").strip() == "down" or "down" in s[max(0, m.start() - 12):m.start()]
        if down:
            lo, hi = -hi, -lo
        return float(lo), float(hi), "qualitative"
    if re.search(r"(?:approximately|about|around)\s+(?:in-line|flat)|\bbe (?:in-line|flat)\b", s):
        return 0.0, 0.0, "numeric"
    m = re.search(rf"({NUM})%", s)
    if m:
        v = _num(m.group(1))
        return v, v, "numeric"
    return None


def guidance_section(text: str) -> str:
    end_all = text.find("Forward-Looking Statements")
    head = [m.start() for m in re.finditer(r"Fiscal Year \d{4} Guidance", text)]
    starts = head or [m.start() for m in re.finditer(r"\b(?:Guidance|Outlook)\b", text[:end_all if end_all > 0 else None])]
    if not starts:
        return ""
    start = starts[0] if head else starts[-1]  # the headline mentions "Guidance" too; the section is the last one
    end = text.find("Forward-Looking Statements", start)
    return text[start:end if end > start else start + 3000]


def sentences(section: str) -> list[str]:
    """Sentences, further split into clauses where one sentence gives two metrics."""
    out = []
    for s in re.split(r"(?<=[.])\s+(?=[A-Z])", section):
        out.extend(c.strip() for c in re.split(r"\s+and (?=(?:organic|core|all-in) )", s) if c.strip())
    return out


def target_fy(section: str, filed: str) -> int:
    years = [int(y) for y in re.findall(r"fiscal (?:year )?(\d{4})", section, flags=re.I)]
    filed_fy = int(filed[:4]) + (1 if filed[5:7] >= "07" else 0)
    # releases filed in July/August give the next year's guidance; the target is the latest year mentioned
    return max([y for y in years if y >= filed_fy - 1] or [filed_fy])


def extract(section: str) -> dict[str, dict]:
    out = {}
    for metric, pat in METRICS.items():
        for sent in sentences(section):
            if not re.search(pat, sent, flags=re.I):
                continue
            if metric == "organic_sales_growth" and re.search(r"all-in", sent, re.I) and not re.search(r"organic sales growth in the range", sent, re.I):
                continue
            if metric == "all_in_sales_growth" and not re.search(r"all-in sales|net sales growth", sent, re.I):
                continue
            # skip sentences that only describe headwinds inside a figure
            if re.search(r"(?:headwind|tailwind|impact) of", sent, re.I) and not re.search(r"growth (?:in the range|of|to be)", sent, re.I):
                continue
            # when a sentence revises a range ("from A to B to C"), use the new one after the last "to a range of"
            target = sent
            if re.search(r"from (?:a range of|the range of)?.*to a range of", sent, re.I):
                target = sent[sent.lower().rfind("to a range of"):]
            parsed = parse_range(target)
            if parsed:
                out[metric] = {"low": parsed[0], "high": parsed[1], "method": parsed[2], "quote": sent}
                break
    return out


def guidance_panel(raw: Path = RAW_DIR) -> pd.DataFrame:
    manifest = json.loads((raw / "filings" / "manifest.json").read_text())
    rows = []
    for f in manifest:
        if f["kind"] != "earnings_release" or not f["document"]:
            continue
        section = guidance_section(text_of(raw / "filings" / f["accession"] / f["document"]))
        if not section:
            continue
        fy = target_fy(section, f["filed"])
        for metric, g in extract(section).items():
            rows.append({"target_fy": fy, "metric": metric, **g, "filed": f["filed"], "accession": f["accession"],
                         "source": filing_url(f["accession"], f["document"])})
    return pd.DataFrame(rows).sort_values(["target_fy", "metric", "filed"]).reset_index(drop=True)


# ---------------------------------------------------------------- actuals

HEADLINE = re.compile(r"FY\s*[’']\s*(\d\d)(?: (?:GAAP|CORE))?:\s*(.{0,220})")


def _signed(tok: str) -> float:
    tok = tok.strip()
    if tok.lower() in ("unchanged", "flat", "0"):
        return 0.0
    return float(tok.replace("%", "").replace("+", "").replace("−", "-"))


def parse_actuals(text: str, fy: int) -> dict[str, dict]:
    """Fiscal-year results stated in the fourth-quarter release headline and cash-flow sentence."""
    out: dict[str, dict] = {}
    for m in HEADLINE.finditer(text[:6000]):
        if 2000 + int(m.group(1)) != fy:
            continue
        line = m.group(0)
        line = line[:line.find("CINCINNATI")] if "CINCINNATI" in line else line
        line = re.split(r"\s+Q\d\s*[’']", line)[0]  # stop at the quarterly headline
        pats = {
            "all_in_sales_growth": r"Net Sales (Unchanged|[+-]?\d+(?:\.\d+)?%)",
            "organic_sales_growth": r"Organic Sales ([+-]?\d+(?:\.\d+)?%)",
            "core_eps_growth": r"Core EPS(?: \$[\d.]+,)? ([+-]?\d+(?:\.\d+)?%)",
            "diluted_eps_growth": r"Diluted (?:Net |and Core )?(?:EPS|Net EPS)(?: \$[\d.]+,)? ([+-]?\d+(?:\.\d+)?%)",
        }
        for metric, pat in pats.items():
            mm = re.search(pat, line)
            if mm and metric not in out:
                out[metric] = {"value": _signed(mm.group(1)), "quote": line.strip()}
        if re.search(r"Diluted and Core EPS", line) and "core_eps_growth" not in out:
            mm = re.search(r"Diluted and Core EPS ([+-]?\d+%)", line)
            if mm:
                out["core_eps_growth"] = {"value": _signed(mm.group(1)), "quote": line.strip()}
    fcf = re.search(rf"[^.]*fiscal (?:year )?{fy}[^.]{{0,40}}(?:with|,) adjusted free cash flow productivity of (\d+)%[^.]*\.", text)
    if not fcf:
        start = text.find(f"Fiscal Year {fy} Results")
        if start >= 0:
            fcf = re.search(r"[^.]*(?:[Aa]djusted free cash flow productivity was|with an? adjusted free cash flow "
                            r"productivity of) (\d+)%[^.]*\.", text[start:start + 4000])
    if fcf:
        out["fcf_productivity"] = {"value": float(fcf.group(1)), "quote": fcf.group(0).strip()}
    return out


def actuals_panel(raw: Path = RAW_DIR) -> pd.DataFrame:
    manifest = json.loads((raw / "filings" / "manifest.json").read_text())
    rows = []
    for f in manifest:
        if f["kind"] != "earnings_release" or not f["document"] or f["filed"][5:7] not in ("07", "08"):
            continue
        fy = int(f["filed"][:4])
        for metric, a in parse_actuals(text_of(raw / "filings" / f["accession"] / f["document"]), fy).items():
            rows.append({"fy": fy, "metric": metric, **a, "filed": f["filed"], "accession": f["accession"],
                         "source": filing_url(f["accession"], f["document"])})
    return pd.DataFrame(rows).sort_values(["fy", "metric"]).reset_index(drop=True)
