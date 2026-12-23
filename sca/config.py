"""Case configuration: company, fiscal years, sources and paths."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
RUNS_DIR = ROOT / "runs"

COMPANY = "The Procter & Gamble Company"
TICKER = "PG"
CIK = 80424
FY_END_MONTH_DAY = "06-30"  # fiscal years end 30 June
FIRST_FY = 2015
LAST_FY = 2026

# SEC asks automated clients to identify themselves with a name and a contact
# email, and refuses requests that do not. Set SEC_USER_AGENT to your own.
# https://www.sec.gov/os/accessing-edgar-data
import os

USER_AGENT = os.environ.get("SEC_USER_AGENT", "")

SEC_DATA = "https://data.sec.gov"
SEC_WWW = "https://www.sec.gov"


def cik10() -> str:
    return f"{CIK:010d}"


def companyfacts_url() -> str:
    return f"{SEC_DATA}/api/xbrl/companyfacts/CIK{cik10()}.json"


def submissions_url(name: str | None = None) -> str:
    return f"{SEC_DATA}/submissions/{name or f'CIK{cik10()}.json'}"


def filing_url(accession: str, document: str = "") -> str:
    return f"{SEC_WWW}/Archives/edgar/data/{CIK}/{accession.replace('-', '')}/{document}"


def fy_end(fy: int) -> str:
    return f"{fy}-{FY_END_MONTH_DAY}"
