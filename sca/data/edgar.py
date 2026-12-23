"""Download SEC EDGAR sources with a provenance record for every file.

Sources:
  companyfacts  data.sec.gov XBRL facts for every filing (group-level items)
  submissions   data.sec.gov filing index (to find 10-Ks and earnings 8-Ks)
  10-K XBRL     instance documents, for segment-level (dimensional) facts
  8-K Ex. 99.1  earnings releases: net-sales drivers and guidance
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from ..config import RAW_DIR, USER_AGENT, companyfacts_url, submissions_url

_last_request = [0.0]


def sha256(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def fetch(url: str, dest: Path, force: bool = False) -> dict:
    """GET url into dest (SEC fair-access: identified client, at most ~8 requests/second)."""
    import requests

    dest.parent.mkdir(parents=True, exist_ok=True)
    if (force or not dest.exists()) and not USER_AGENT:
        raise RuntimeError('set SEC_USER_AGENT, e.g. SEC_USER_AGENT="Your Name you@example.com" (SEC fair-access policy)')
    if force or not dest.exists():
        wait = 0.13 - (time.monotonic() - _last_request[0])
        if wait > 0:
            time.sleep(wait)
        r = requests.get(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"}, timeout=120)
        _last_request[0] = time.monotonic()
        r.raise_for_status()
        dest.write_bytes(r.content)
    rec = {
        "url": url,
        "file": str(dest.relative_to(dest.parents[1])) if len(dest.parents) > 1 else dest.name,
        "bytes": dest.stat().st_size,
        "sha256": sha256(dest),
        "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    Path(f"{dest}.provenance.json").write_text(json.dumps(rec, indent=2))
    return rec


def download_companyfacts(raw: Path = RAW_DIR, force: bool = False) -> Path:
    from ..config import cik10

    dest = raw / f"companyfacts_CIK{cik10()}.json"
    fetch(companyfacts_url(), dest, force)
    return dest


def download_submissions(raw: Path = RAW_DIR, force: bool = False) -> list[Path]:
    from ..config import cik10

    first = raw / "submissions" / f"CIK{cik10()}.json"
    fetch(submissions_url(), first, force)
    paths = [first]
    for f in json.loads(first.read_text())["filings"].get("files", []):
        p = raw / "submissions" / f["name"]
        fetch(submissions_url(f["name"]), p, force)
        paths.append(p)
    return paths


def annual_and_earnings_filings(raw: Path = RAW_DIR, first_fy: int | None = None) -> list[dict]:
    """10-Ks and earnings 8-Ks (item 2.02) from the submissions index, oldest first."""
    from ..config import FIRST_FY, cik10

    first_fy = first_fy or FIRST_FY
    out = []
    for p in sorted((raw / "submissions").glob(f"CIK{cik10()}*.json")):
        if p.name.endswith(".provenance.json"):
            continue
        d = json.loads(p.read_text())
        r = d["filings"]["recent"] if "filings" in d else d
        for i, form in enumerate(r["form"]):
            if r["filingDate"][i] < f"{first_fy - 1}-07-01":
                continue
            if form == "10-K" or (form == "8-K" and "2.02" in r["items"][i]):
                out.append({"form": form, "filed": r["filingDate"][i], "accession": r["accessionNumber"][i],
                            "primary": r["primaryDocument"][i], "report_date": r["reportDate"][i]})
    return sorted({f["accession"]: f for f in out}.values(), key=lambda f: f["filed"])


def download_filing_documents(filings: list[dict], raw: Path = RAW_DIR, force: bool = False) -> list[dict]:
    """For each filing fetch its index, then the XBRL instance (10-K) or exhibit 99.1 (8-K)."""
    from ..config import filing_url

    done = []
    for f in filings:
        folder = raw / "filings" / f["accession"]
        idx = folder / "index.json"
        fetch(filing_url(f["accession"], "index.json"), idx, force)
        items = json.loads(idx.read_text())["directory"]["item"]
        names = [i["name"] for i in items]
        size = {i["name"]: int(i["size"] or 0) for i in items}
        if f["form"] == "10-K":
            # inline-XBRL filings have an extracted *_htm.xml instance; older ones a plain .xml
            cands = [n for n in names if n.endswith("_htm.xml")] or [
                n for n in names if n.endswith(".xml") and n.startswith("pg-")
                and not any(n.endswith(s) for s in ("_cal.xml", "_def.xml", "_lab.xml", "_pre.xml"))]
            kind = "xbrl_instance"
        else:
            flat = {n: n.lower().replace("-", "").replace("_", "") for n in names}
            cands = [n for n, f in flat.items() if f.endswith(".htm") and ("ex99" in f or "exhibit9" in f)]
            if not cands:  # older filings: the exhibit is the largest document other than the cover
                others = [n for n in names if n.endswith(".htm") and n != f["primary"] and not n.startswith("R")
                          and "index" not in n]
                cands = sorted(others, key=lambda n: -size.get(n, 0))[:1]
            kind = "earnings_release"
        if not cands:
            done.append(f | {"document": None, "kind": kind})
            continue
        doc = sorted(cands, key=len)[0]
        fetch(filing_url(f["accession"], doc), folder / doc, force)
        done.append(f | {"document": doc, "kind": kind})
    (raw / "filings" / "manifest.json").write_text(json.dumps(done, indent=2))
    return done
