"""Group-level annual panel from SEC XBRL companyfacts, one citation per value.

Each item has an ordered list of XBRL concepts (P&G changed tags over the
years). A value is taken from the 10-K filed for that fiscal year ("as first
reported"), so budget-vs-actual compares guidance with what was reported at
the time, not with later restatements. Every value keeps the concept, the
accession number and the filing date it came from.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from ..config import FIRST_FY, LAST_FY, filing_url, fy_end

DURATION, INSTANT = "duration", "instant"

ITEMS: dict[str, tuple[str, list[str]]] = {
    # income statement
    "revenue": (DURATION, ["Revenues", "SalesRevenueNet", "RevenueFromContractWithCustomerExcludingAssessedTax"]),
    "cogs": (DURATION, ["CostOfGoodsAndServicesSold", "CostOfGoodsSold"]),
    "sga": (DURATION, ["SellingGeneralAndAdministrativeExpense"]),
    "operating_income": (DURATION, ["OperatingIncomeLoss"]),
    "interest_expense": (DURATION, ["InterestExpenseNonoperating", "InterestExpense"]),
    "interest_income": (DURATION, ["InvestmentIncomeInterest"]),
    "pretax_income_domestic": (DURATION, ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic"]),
    "pretax_income_foreign": (DURATION, ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesForeign"]),
    "pretax_income_reported": (DURATION, ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"]),
    "income_tax": (DURATION, ["IncomeTaxExpenseBenefit"]),
    "net_income_incl_nci": (DURATION, ["ProfitLoss", "IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest"]),
    "discontinued_ops": (DURATION, ["IncomeLossFromDiscontinuedOperationsNetOfTax"]),
    "net_income": (DURATION, ["NetIncomeLoss"]),
    "eps_diluted": (DURATION, ["EarningsPerShareDiluted"]),
    "diluted_shares": (DURATION, ["WeightedAverageNumberOfDilutedSharesOutstanding"]),
    "rnd": (DURATION, ["ResearchAndDevelopmentExpense"]),
    "advertising": (DURATION, ["AdvertisingExpense"]),
    # cash flow
    "dna": (DURATION, ["DepreciationDepletionAndAmortization"]),
    "cfo": (DURATION, ["NetCashProvidedByUsedInOperatingActivities"]),
    "capex": (DURATION, ["PaymentsToAcquirePropertyPlantAndEquipment"]),
    "dividends_paid": (DURATION, ["PaymentsOfDividends"]),
    "buybacks": (DURATION, ["PaymentsForRepurchaseOfCommonStock"]),
    "acquisitions": (DURATION, ["PaymentsToAcquireBusinessesNetOfCashAcquired"]),
    # balance sheet
    "total_assets": (INSTANT, ["Assets"]),
    "current_assets": (INSTANT, ["AssetsCurrent"]),
    "current_liabilities": (INSTANT, ["LiabilitiesCurrent"]),
    "cash": (INSTANT, ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"]),
    "debt_current": (INSTANT, ["DebtCurrent"]),
    "debt_noncurrent": (INSTANT, ["LongTermDebtNoncurrent"]),
    "equity_total": (INSTANT, ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "StockholdersEquity"]),
    "goodwill": (INSTANT, ["Goodwill"]),
    "intangibles": (INSTANT, ["IntangibleAssetsNetExcludingGoodwill"]),
    "ppe_net": (INSTANT, ["PropertyPlantAndEquipmentNet"]),
    "inventory": (INSTANT, ["InventoryNet"]),
    "receivables": (INSTANT, ["AccountsReceivableNetCurrent"]),
    "payables": (INSTANT, ["AccountsPayableCurrent"]),
}


@dataclass(frozen=True)
class Fact:
    fy: int
    item: str
    value: float
    unit: str
    concept: str
    accession: str
    form: str
    filed: str
    derived: str = ""

    @property
    def source(self) -> str:
        return filing_url(self.accession) if self.accession else ""


def load_companyfacts(path: Path) -> dict:
    return json.loads(Path(path).read_text())


def _pick(facts: dict, concepts: list[str], fy: int, kind: str):
    end = fy_end(fy)
    us = facts["facts"].get("us-gaap", {})
    for concept in concepts:
        node = us.get(concept)
        if not node:
            continue
        for unit, arr in node["units"].items():
            for u in arr:
                if u.get("form") != "10-K" or u.get("end") != end or u.get("fy") != fy:
                    continue
                has_start = "start" in u
                if kind == INSTANT and has_start:
                    continue
                if kind == DURATION:
                    if not has_start:
                        continue
                    if (date.fromisoformat(end) - date.fromisoformat(u["start"])).days < 350:
                        continue  # a quarter, not the year
                return concept, unit, u
    return None


def group_panel(facts: dict, first: int = FIRST_FY, last: int = LAST_FY) -> pd.DataFrame:
    """Long table: one row per (fiscal year, item) with value and citation."""
    rows: list[Fact] = []
    for fy in range(first, last + 1):
        for item, (kind, concepts) in ITEMS.items():
            hit = _pick(facts, concepts, fy, kind)
            if hit:
                concept, unit, u = hit
                rows.append(Fact(fy, item, float(u["val"]), unit, concept, u["accn"], u["form"], u["filed"]))
    df = pd.DataFrame([r.__dict__ | {"source": r.source} for r in rows])
    return _derive(df)


def _derive(df: pd.DataFrame) -> pd.DataFrame:
    """Items P&G did not tag every year, rebuilt from tagged components (flagged)."""
    out = [df]
    wide = df.pivot(index="fy", columns="item", values="value")
    for fy in wide.index:
        w = wide.loc[fy]
        if pd.isna(w.get("pretax_income_reported")):
            if pd.notna(w.get("pretax_income_domestic")) and pd.notna(w.get("pretax_income_foreign")):
                v, how = w["pretax_income_domestic"] + w["pretax_income_foreign"], "domestic + foreign"
            elif pd.notna(w.get("net_income_incl_nci")) and pd.notna(w.get("income_tax")):
                v, how = w["net_income_incl_nci"] + w["income_tax"], "net income incl. NCI + income tax"
            else:
                continue
            out.append(pd.DataFrame([{"fy": fy, "item": "pretax_income_reported", "value": v, "unit": "USD",
                                      "concept": "", "accession": "", "form": "", "filed": "",
                                      "derived": how, "source": ""}]))
    df = pd.concat(out, ignore_index=True)
    df.loc[df["item"] == "pretax_income_reported", "item"] = "pretax_income"
    return df.sort_values(["fy", "item"]).reset_index(drop=True)


def wide(panel: pd.DataFrame) -> pd.DataFrame:
    return panel.pivot(index="fy", columns="item", values="value")
