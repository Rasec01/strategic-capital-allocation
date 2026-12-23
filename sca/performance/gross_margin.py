"""Core gross-margin bridges, quarter by quarter, as P&G explains them in its releases.

Every component is a phrase copied from the release; the number is read from
the phrase. Tests check that each phrase is verbatim and that the components
add up to the currency-neutral change P&G states for the quarter.
"""
from __future__ import annotations

import re

import pandas as pd

LABELS = {"pricing": "Pricing", "productivity": "Productivity savings", "input_costs": "Commodities, tariffs, freight",
          "mix": "Product mix", "reinvestment": "Product reinvestment", "other": "Other and rounding",
          "fx": "Foreign exchange", "non_core": "Restructuring (non-core)"}
P, S, C, M, R, O = "pricing", "productivity", "input_costs", "mix", "reinvestment", "other"

# (fy, quarter): (filed, reported change, core change, currency-neutral core change, components), all in basis points.
# When a release merges a small item with "other impacts", the item keeps its main category.
BRIDGES = {
    (2023, "Q1"): ("2022-10-19", -160, -160, -130, [
        (C, -1, "510 basis points of increased commodity and input material costs"), (C, -1, "40 basis points of higher freight costs"),
        (R, -1, "30 basis of product/package reinvestments"), (M, -1, "130 basis points of negative product mix and other impacts"),
        (P, 1, "470 basis points from increased pricing"), (S, 1, "110 basis points from gross productivity savings")]),
    (2023, "Q2"): ("2023-01-19", -160, -160, -100, [
        (C, -1, "380 basis points of increased commodity and input material costs"), (M, -1, "130 basis points of negative product mix"),
        (O, -1, "140 basis points of capacity start-up costs and other impacts"),
        (P, 1, "470 basis points from increased pricing"), (S, 1, "80 basis points from gross productivity savings")]),
    (2023, "Q3"): ("2023-04-21", 150, 150, 220, [
        (P, 1, "470 basis points from increased pricing"), (S, 1, "210 basis points from gross productivity savings"),
        (C, -1, "270 basis points of increased commodity and input material costs"), (M, -1, "140 basis points of negative product mix"),
        (R, -1, "50 basis points of product reinvestments and other impacts")]),
    (2023, "Q4"): ("2023-07-28", 380, 380, 450, [
        (P, 1, "340 basis points of pricing benefit"), (S, 1, "290 basis points of productivity savings"),
        (C, -1, "110 basis points of contract material price increases net of a modest reduction in commodities"),
        (R, -1, "20 basis points of product and package reinvestments"), (M, -1, "50 basis points of negative product mix and other impacts")]),
    (2024, "Q1"): ("2023-10-18", 460, 460, 520, [
        (P, 1, "330 basis points from increased pricing"), (C, 1, "160 basis points of favorable commodity costs"),
        (S, 1, "150 basis points from gross productivity savings"), (M, -1, "60 basis points of negative product mix"),
        (R, -1, "60 basis points of product reinvestments and other impacts")]),
    (2024, "Q2"): ("2024-01-23", 520, 520, 590, [
        (S, 1, "240 basis points from gross productivity savings"), (C, 1, "200 basis points of favorable commodity costs"),
        (P, 1, "190 basis points from increased pricing"), (R, -1, "40 basis points of product reinvestments and other impacts")]),
    (2024, "Q3"): ("2024-04-19", 300, 310, 400, [
        (S, 1, "260 basis points from gross productivity savings"), (C, 1, "130 basis points of favorable commodity costs"),
        (P, 1, "130 basis points from increased pricing"), (M, -1, "100 basis points of unfavorable gross margin product mix"),
        (R, -1, "20 basis points of product reinvestments and other impacts")]),
    (2024, "Q4"): ("2024-07-30", 120, 140, 180, [
        (S, 1, "210 basis points of productivity savings"), (C, 1, "100 basis points of lower commodity costs"),
        (P, 1, "40 basis points of pricing benefit"), (M, -1, "130 basis points of unfavorable product mix"),
        (R, -1, "40 basis points of product/package reinvestments and other impacts")]),
    (2025, "Q1"): ("2024-10-18", 10, 0, 10, [
        (S, 1, "170 basis points from gross productivity savings"), (P, 1, "30 basis points from increased pricing"),
        (C, -1, "90 basis points of unfavorable commodity costs"), (M, -1, "60 basis points of unfavorable mix"),
        (R, -1, "40 basis points of product reinvestments")]),
    (2025, "Q2"): ("2025-01-22", -30, -30, -20, [
        (S, 1, "Gross productivity savings of 150 basis points"), (P, 1, "increased pricing of 30 basis points"),
        (M, -1, "110 basis points of unfavorable mix"), (C, -1, "50 basis points of unfavorable commodity costs"),
        (R, -1, "40 basis points of product reinvestments and transportation services costs")]),
    (2025, "Q3"): ("2025-04-24", -20, -30, -10, [
        (S, 1, "gross productivity savings of 160 basis points"), (P, 1, "increased pricing of 30 basis points"),
        (M, -1, "120 basis points of unfavorable mix"), (R, -1, "40 basis points of product reinvestments"),
        (C, -1, "30 basis points of unfavorable commodity costs"), (O, -1, "10 basis points of rounding and other items")]),
    (2025, "Q4"): ("2025-07-29", -50, -70, -50, [
        (M, -1, "150 basis points of unfavorable product mix"), (R, -1, "70 basis points of product/package reinvestments"),
        (C, -1, "40 basis points of higher commodity costs"), (C, -1, "40 basis points of higher costs from tariffs"),
        (O, -1, "40 basis points of other miscellaneous items and rounding"),
        (S, 1, "240 basis points of productivity savings"), (P, 1, "50 basis points of pricing benefit")]),
    (2026, "Q1"): ("2025-10-24", -70, -50, -30, [
        (S, 1, "gross productivity savings of 140 basis points"), (P, 1, "increased pricing of 50 basis points"),
        (O, 1, "20 basis points of rounding and other items"), (M, -1, "100 basis points of unfavorable mix"),
        (R, -1, "70 basis points of product reinvestments"), (C, -1, "70 basis points of higher costs from tariffs and commodities")]),
    (2026, "Q2"): ("2026-01-22", -120, -50, -30, [
        (S, 1, "gross productivity savings of 160 basis points"), (P, 1, "increased pricing of 50 basis points"),
        (M, -1, "120 basis points of unfavorable mix"), (R, -1, "60 basis points of product reinvestments"),
        (C, -1, "60 basis points of higher costs from tariffs")]),
    (2026, "Q3"): ("2026-04-24", -150, -100, -100, [
        (M, -1, "180 basis points of unfavorable mix"), (R, -1, "100 basis points of reinvestments"),
        (C, -1, "50 basis points of higher costs from tariffs"), (O, -1, "20 basis points of rounding and other items"),
        (C, -1, "10 basis points of unfavorable commodity costs"),
        (S, 1, "gross productivity savings of 210 basis points"), (P, 1, "increased pricing of 50 basis points")]),
    (2026, "Q4"): ("2026-07-29", -60, 0, 0, [
        (S, 1, "160 basis points of productivity savings"),
        (C, 1, "40 basis points of net tariff benefit from recognized recoveries and higher costs"),
        (O, 1, "20 basis points of other miscellaneous items and rounding"), (P, 1, "10 basis points of pricing benefit"),
        (M, -1, "120 basis points of unfavorable product mix"), (R, -1, "70 basis points of product/package reinvestments"),
        (C, -1, "40 basis points of higher commodity costs")]),
    (2027, "Q1"): ("2026-10-22", -160, -150, -150, [
        (C, -1, "140 basis points of higher costs from commodities"), (R, -1, "140 basis points of product reinvestments"),
        (M, -1, "50 basis points of unfavorable mix"), (O, -1, "10 basis points of rounding and other items"),
        (S, 1, "120 basis points of gross productivity savings"),
        (C, 1, "50 basis points of tariff impact from lower costs and recognized recoveries"),
        (P, 1, "20 basis points of increased pricing")]),
}


def bps(phrase: str) -> int:
    return int(re.search(r"(\d+) basis", phrase).group(1))


def quarterly_gross_margin() -> pd.DataFrame:
    """Long table: one row per component, plus the FX and non-core steps to the reported change."""
    rows = []
    for (fy, q), (filed, reported, core, neutral, parts) in BRIDGES.items():
        for cat, sign, phrase in parts:
            rows.append({"fy": fy, "period": q, "category": cat, "bps": sign * bps(phrase), "quote": phrase, "filed": filed})
        rows.append({"fy": fy, "period": q, "category": "fx", "bps": core - neutral, "quote": "core less currency-neutral change", "filed": filed})
        rows.append({"fy": fy, "period": q, "category": "non_core", "bps": reported - core, "quote": "reported less core change", "filed": filed})
    df = pd.DataFrame(rows)
    df.insert(3, "label", df["category"].map(LABELS))
    return df


def annual_gross_margin(quarters: pd.DataFrame) -> pd.DataFrame:
    """Average of the four quarterly bridges, weighted by net sales (an approximation of the full year)."""
    g = quarterly_gross_margin().groupby(["fy", "period", "category"], as_index=False)["bps"].sum()
    w = quarters[quarters["segment"] == "Total P&G"][["fy", "period", "net_sales"]]
    g = g.merge(w, on=["fy", "period"])
    n = g.groupby("fy")["period"].nunique()
    g = g[g["fy"].isin(n[n == 4].index)]
    total = w.groupby("fy")["net_sales"].sum()
    g["bps"] = g["bps"] * g["net_sales"] / g["fy"].map(total)
    out = g.groupby(["fy", "category"], as_index=False)["bps"].sum()
    out["label"] = out["category"].map(LABELS)
    return out
