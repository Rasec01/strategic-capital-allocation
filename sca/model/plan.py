"""Driver-based five-year plan, FY2027–FY2031, by segment.

The same equations are written as live formulas in the Excel model
(sca/model/excel.py); tests recalculate the workbook and require both to agree.

Per segment s and year t:
  organic growth     g_org = volume + price + mix
  net sales          S_t = S_{t-1} x (1 + g_org + fx + acquisitions)
  pre-tax earnings   EBT_t = S_t x margin_t
  D&A                DA_t = S_t x da_ratio
  capex              CX_t = group capex (capex% x group sales) x the segment's share of capex
Group:
  pre-tax            = sum of segments + Corporate
  net earnings       = pre-tax x (1 - tax rate); attributable = net earnings x (1 - NCI share)
  operating cash     = net earnings + D&A - change in working capital (nwc% x change in sales)
  free cash flow     = operating cash - capex; FCF productivity = FCF / attributable earnings
  net debt           = prior + dividends + buybacks + acquisitions - FCF
  diluted shares     = prior - buybacks / share price
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

SEGMENTS = ["Beauty", "Grooming", "Health Care", "Fabric & Home Care", "Baby, Feminine & Family Care"]
YEARS = [2027, 2028, 2029, 2030, 2031]
BASE = 2026


@dataclass
class Assumptions:
    """Inputs. Every number has a source or is labelled as an assumption in SOURCES."""
    # per segment, per year (percentage points)
    volume: dict[str, list[float]] = field(default_factory=dict)
    price: dict[str, list[float]] = field(default_factory=dict)
    mix: dict[str, list[float]] = field(default_factory=dict)
    fx: dict[str, list[float]] = field(default_factory=dict)
    acquisitions: dict[str, list[float]] = field(default_factory=dict)
    ebt_margin: dict[str, list[float]] = field(default_factory=dict)  # fraction
    da_ratio: dict[str, float] = field(default_factory=dict)
    capex_share: dict[str, float] = field(default_factory=dict)
    # group, per year
    capex_pct_sales: list[float] = field(default_factory=list)  # percent
    corporate_sales: list[float] = field(default_factory=list)  # $m
    corporate_ebt: list[float] = field(default_factory=list)  # $m
    corporate_da: list[float] = field(default_factory=list)  # $m
    net_interest: list[float] = field(default_factory=list)  # $m, interest expense less interest income inside pre-tax earnings
    tax_rate: float = 0.0
    nci_share: float = 0.0
    nwc_pct_sales: float = 0.0
    dividend_growth: float = 0.0
    buybacks: list[float] = field(default_factory=list)  # $m
    acquisition_cash: list[float] = field(default_factory=list)  # $m
    share_price: list[float] = field(default_factory=list)  # $ per share, for buyback share count
    # FY2026 base (actuals)
    base_sales: dict[str, float] = field(default_factory=dict)
    base_corporate_sales: float = 0.0
    base_net_debt: float = 0.0
    base_dividends: float = 0.0
    base_shares: float = 0.0  # millions, diluted
    base_net_income: float = 0.0  # attributable, $m
    base_eps: float = 0.0
    sources: dict[str, str] = field(default_factory=dict)


def project(a: Assumptions) -> pd.DataFrame:
    """Long table (scope, item, fy, value) including the FY2026 base year."""
    rows = []

    def put(scope, item, fy, value):
        rows.append({"scope": scope, "item": item, "fy": fy, "value": float(value)})

    group_sales = {BASE: sum(a.base_sales.values()) + a.base_corporate_sales}
    for s in SEGMENTS:
        put(s, "sales", BASE, a.base_sales[s])
    put("Corporate", "sales", BASE, a.base_corporate_sales)

    seg_sales = {s: a.base_sales[s] for s in SEGMENTS}
    for i, fy in enumerate(YEARS):
        total = 0.0
        for s in SEGMENTS:
            org = a.volume[s][i] + a.price[s][i] + a.mix[s][i]
            growth = org + a.fx[s][i] + a.acquisitions[s][i]
            seg_sales[s] = seg_sales[s] * (1 + growth / 100)
            put(s, "organic_growth", fy, org)
            put(s, "sales_growth", fy, growth)
            put(s, "sales", fy, seg_sales[s])
            total += seg_sales[s]
        total += a.corporate_sales[i]
        put("Corporate", "sales", fy, a.corporate_sales[i])
        group_sales[fy] = total

    nd, shares, divs = a.base_net_debt, a.base_shares, a.base_dividends
    for i, fy in enumerate(YEARS):
        capex_total = a.capex_pct_sales[i] / 100 * group_sales[fy]
        ebt = da = 0.0
        for s in SEGMENTS:
            sales = next(r["value"] for r in rows if r["scope"] == s and r["item"] == "sales" and r["fy"] == fy)
            e = sales * a.ebt_margin[s][i]
            d = sales * a.da_ratio[s]
            c = capex_total * a.capex_share[s]
            put(s, "ebt", fy, e)
            put(s, "da", fy, d)
            put(s, "capex", fy, c)
            ebt += e
            da += d
        ebt += a.corporate_ebt[i]
        da += a.corporate_da[i]
        ebitda = ebt + a.net_interest[i] + da
        put("Corporate", "ebt", fy, a.corporate_ebt[i])
        net = ebt * (1 - a.tax_rate)
        attrib = net * (1 - a.nci_share)
        dnwc = a.nwc_pct_sales / 100 * (group_sales[fy] - group_sales[fy - 1])
        cfo = net + da - dnwc
        fcf = cfo - capex_total
        divs = divs * (1 + a.dividend_growth / 100)
        prev_shares = shares
        shares = shares - a.buybacks[i] / a.share_price[i]
        dividends = divs * shares / a.base_shares
        nd = nd + dividends + a.buybacks[i] + a.acquisition_cash[i] - fcf
        eps = attrib / ((prev_shares + shares) / 2)
        g = {"sales": group_sales[fy], "sales_growth": (group_sales[fy] / group_sales[fy - 1] - 1) * 100,
             "ebt": ebt, "tax": ebt * a.tax_rate, "net_income": net, "net_income_attrib": attrib, "da": da,
             "ebitda": ebitda, "capex": capex_total, "capex_pct_sales": capex_total / group_sales[fy] * 100,
             "change_nwc": dnwc, "cfo": cfo, "fcf": fcf, "fcf_productivity": fcf / attrib * 100,
             "dividends": dividends, "buybacks": a.buybacks[i], "acquisitions": a.acquisition_cash[i],
             "net_debt": nd, "net_debt_to_ebitda": nd / ebitda, "diluted_shares": shares, "eps": eps}
        for k, v in g.items():
            put("Group", k, fy, v)
    put("Group", "sales", BASE, group_sales[BASE])
    put("Group", "net_income_attrib", BASE, a.base_net_income)
    put("Group", "eps", BASE, a.base_eps)
    put("Group", "net_debt", BASE, a.base_net_debt)
    put("Group", "diluted_shares", BASE, a.base_shares)
    return pd.DataFrame(rows)


def wide(df: pd.DataFrame) -> pd.DataFrame:
    return df.pivot_table(index=["scope", "item"], columns="fy", values="value")
