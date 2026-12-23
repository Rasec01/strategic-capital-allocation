"""The tables of the Power BI model, shaped from data/processed. Money is in $ million unless the column says otherwise."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..config import PROCESSED_DIR

SEGMENTS = ["Fabric & Home Care", "Baby, Feminine & Family Care", "Beauty", "Health Care", "Grooming", "Corporate"]
METHODS = {"optimiser": "Optimiser", "ranked by npv": "Ranked by NPV", "ranked by irr": "Ranked by IRR", "ranked by pi": "Ranked by profitability index"}
FUNDING = {"plan": "Plan only", "portfolio, funded with debt": "Projects, new debt",
           "portfolio, funded by lower buybacks": "Projects, fewer buybacks"}
CASES = {"plan": "Plan", "input costs (FY2022 replay)": "Input costs, as FY2022", "strong dollar (FY2023 replay)": "Strong dollar, as FY2023",
         "price war (hypothetical)": "Price war (hypothetical)", "combined": "All three together"}
GUIDED = {"organic_sales_growth": "Organic sales growth", "all_in_sales_growth": "Net sales growth", "core_eps_growth": "Core EPS growth",
          "fcf_productivity": "Free cash flow productivity", "capex_pct_sales": "Capital spending, % of sales"}


@dataclass
class Table:
    df: pd.DataFrame
    about: str
    sort: dict[str, str] | None = None  # column -> column it is sorted by
    hidden: tuple = ()
    key: str | None = None


def _read(name: str) -> pd.DataFrame:
    return pd.read_csv(PROCESSED_DIR / f"{name}.csv")


def _group() -> pd.DataFrame:
    g = _read("group_panel").pivot(index="fy", columns="item", values="value")
    m = g / 1e6
    core = _read("perf_core_eps").set_index("fy")["core_eps"]
    past = pd.DataFrame({
        "Net sales": m["revenue"], "Pre-tax income": m["pretax_income"], "Free cash flow": m["cfo"] - m["capex"], "Capital spending": m["capex"],
        "Dividends": m["dividends_paid"], "Buybacks": m["buybacks"], "Net debt": m["debt_current"] + m["debt_noncurrent"] - m["cash"],
        "EBITDA": m["pretax_income"] + m["interest_expense"] - m["interest_income"] + m["dna"], "Diluted EPS": g["eps_diluted"], "Core EPS": core})
    p = _read("plan_base")
    p = p[(p["scope"] == "Group") & (p["fy"] >= 2027)].pivot(index="fy", columns="item", values="value")
    plan = pd.DataFrame({"Net sales": p["sales"], "Pre-tax income": p["ebt"], "Free cash flow": p["fcf"], "Capital spending": p["capex"],
                         "Dividends": p["dividends"], "Buybacks": p["buybacks"], "Net debt": p["net_debt"],
                         "EBITDA": p["net_debt"] / p["net_debt_to_ebitda"], "Diluted EPS": p["eps"], "Core EPS": np.nan})
    return pd.concat([past.loc[2016:2026], plan]).rename_axis("Fiscal year").reset_index()


def _segments() -> pd.DataFrame:
    s = _read("segment_panel")
    s = s[s["fy"] >= 2016].pivot(index=["fy", "segment"], columns="item", values="value") / 1e6
    past = s.rename(columns={"revenue": "Sales", "pretax_income": "Segment pre-tax income", "capex": "Segment capital spending"})
    p = _read("plan_base")
    p = p[(p["scope"] != "Group") & (p["fy"] >= 2027)].pivot(index=["fy", "scope"], columns="item", values="value").rename_axis(["fy", "segment"])
    plan = p.rename(columns={"sales": "Sales", "ebt": "Segment pre-tax income", "capex": "Segment capital spending"})
    cols = ["Sales", "Segment pre-tax income", "Segment capital spending"]
    return pd.concat([past[cols], plan[cols]]).reset_index().rename(columns={"fy": "Fiscal year", "segment": "Segment"})


def _starts(text: str) -> list[tuple[str, int]]:
    return [(a, int(b)) for a, b in (x.split(":") for x in text.split())]


def build() -> dict[str, Table]:
    from ..capital.evaluate import cash_flows
    from ..capital.inputs import load
    from ..capital.projects import BOLT_ON

    t: dict[str, Table] = {}
    years = range(2016, 2032)
    t["Fiscal Year"] = Table(pd.DataFrame({"Fiscal year": list(years), "Year": [f"FY{y}" for y in years],
                                           "Period": ["Actual" if y <= 2026 else "Plan" for y in years]}),
                             "P&G fiscal years end on 30 June. FY2016-FY2026 are reported, FY2027-FY2031 are the plan.",
                             {"Year": "Fiscal year"}, key="Fiscal year")
    t["Segment"] = Table(pd.DataFrame({"Segment": SEGMENTS, "Segment order": range(1, 7)}), "P&G's reportable segments, plus Corporate.",
                         {"Segment": "Segment order"}, ("Segment order",), "Segment")
    t["Group Financials"] = Table(_group(), "Group results from the 10-Ks and the base plan. EPS is reported diluted EPS; core EPS exists for actual years only.")
    t["Segment Financials"] = Table(_segments(), "Segment results from the 10-Ks and the base plan.")

    pvm = _read("perf_pvm_annual")
    pvm = pvm[pvm["segment"] != "Group"]
    drivers = ["volume", "price", "mix", "fx", "other", "corporate", "rounding"]
    names = ["Volume", "Price", "Mix", "Currency", "Deals, other", "Corporate", "Rounding"]
    long = pvm.melt(["fy", "segment"], drivers, "d", "Change in sales")
    long["Driver order"] = long["d"].map({d: i for i, d in enumerate(drivers, 1)})
    long["Driver"] = long["d"].map(dict(zip(drivers, names)))
    t["Sales Bridge"] = Table(long.rename(columns={"fy": "Fiscal year", "segment": "Segment"})[["Fiscal year", "Segment", "Driver", "Driver order", "Change in sales"]],
                              "Year-on-year change in net sales by driver, from the quarterly releases.", {"Driver": "Driver order"}, ("Driver order",))
    gm = _read("perf_gross_margin_annual")
    order = {"Pricing": 1, "Productivity savings": 2, "Commodities, tariffs, freight": 3, "Product mix": 4, "Product reinvestment": 5,
             "Foreign exchange": 6, "Restructuring (non-core)": 7, "Other and rounding": 8}
    gm["Margin driver order"] = gm["label"].map(order)
    gm["label"] = gm["label"].replace({"Productivity savings": "Savings", "Commodities, tariffs, freight": "Input costs", "Product reinvestment": "Product upgrades",
                                       "Foreign exchange": "Currency", "Restructuring (non-core)": "One-off costs"})
    t["Margin Bridge"] = Table(gm.rename(columns={"fy": "Fiscal year", "label": "Margin driver", "bps": "Change in basis points"})[
                                   ["Fiscal year", "Margin driver", "Margin driver order", "Change in basis points"]],
                               "Year-on-year change in gross margin by driver, basis points.", {"Margin driver": "Margin driver order"}, ("Margin driver order",))
    v = _read("perf_variance")
    v = v[v["stage"] == "initial"]
    parts = pd.concat([v[["fy", "sales_var_organic"]].set_axis(["Fiscal year", "Variance"], axis=1).assign(Cause="Organic growth"),
                       v[["fy", "sales_var_fx_portfolio"]].set_axis(["Fiscal year", "Variance"], axis=1).assign(Cause="Currency and portfolio changes")])
    t["Sales Variance"] = Table(parts[["Fiscal year", "Cause", "Variance"]], "Net sales against the first guidance of each year, taken at its midpoint.")
    b = _read("budget_vs_actual")
    b = b[b["metric"].isin(GUIDED)].copy()
    rng = lambda lo, hi: "" if pd.isna(lo) else (f"{lo:g}%" if lo == hi else f"{lo:g}% to {hi:g}%")
    b["First guidance"] = [rng(a, c) for a, c in zip(b["initial_low"], b["initial_high"])]
    b["Result"] = b["vs_initial"].map({"below": "Below range", "within": "In range", "above": "Above range"}).fillna("No first range")
    b.loc[b["actual"].isna(), "Result"] = "Year in progress"
    b["Metric order"] = b["metric"].map({m: i for i, m in enumerate(GUIDED, 1)})
    b["Guided metric"] = b["metric"].map(GUIDED)
    t["Guidance"] = Table(b.rename(columns={"fy": "Fiscal year", "actual": "Actual, %"})[["Fiscal year", "Guided metric", "Metric order", "First guidance", "Actual, %", "Result"]],
                          "P&G's own guidance used as the budget, against what it later reported.", {"Guided metric": "Metric order"}, ("Metric order",))
    k = _read("perf_tracker")
    t["Year To Date"] = Table(pd.DataFrame({
        "Reported unit": k["segment"].replace("Fabric & Home Care + Corporate", "Fabric & Home + Corporate"), "Unit order": range(1, len(k) + 1), "Plan sales growth, %": k["plan_growth"], "Q1 sales growth, %": k["ytd_growth"],
        "Growth still needed, %": k["required_growth"], "Q1 pre-tax margin, %": k["ytd_margin"], "Margin still needed, %": k["required_margin"],
        "Same months last year, %": k["py_rest_margin"]}), "FY2027 after one quarter: what the other three must deliver to reach the plan.",
        {"Reported unit": "Unit order"}, ("Unit order",))

    projects, ctx, _, _ = load()
    cp = _read("cap_projects").set_index("id")
    t["Projects"] = Table(pd.DataFrame({
        "Project ID": [p.id for p in projects], "Project": [p.name for p in projects], "Segment": [p.segment for p in projects],
        "Type": [p.type.capitalize() for p in projects], "Investment": [p.capex for p in projects], "IRR": cp["irr"].to_numpy(),
        "Profitability index": cp["pi"].to_numpy(), "Payback, years": cp["payback"].to_numpy(),
        "Mandatory": ["Yes" if p.mandatory else "No" for p in projects]}),
        "HYPOTHETICAL projects, sized from P&G's published segment figures. P&G does not publish project-level data.", key="Project ID")
    rows = []
    g = BOLT_ON["terminal_growth"]
    for p in projects:
        f = cash_flows(p, ctx)
        for y in range(len(f["fcf"])):
            rows.append((p.id, y, f["fcf"][y], f["terminal"][y] * (ctx.wacc - g)))
    t["Project Cash Flows"] = Table(pd.DataFrame(rows, columns=["Project ID", "Project year", "Cash flow", "Perpetuity cash flow"]),
                                    "Yearly cash flows by project; year 0 is the start year. The perpetuity cash flow is the bolt-ons' cash flow after the last year.")
    pf = _read("cap_portfolios")
    t["Selection Method"] = Table(pd.DataFrame({"Selection method": list(METHODS.values()), "Method order": range(1, 5)}),
                                  "How the projects are chosen under the same budget and debt limits.", {"Selection method": "Method order"}, ("Method order",), "Selection method")
    st = [(METHODS[r.portfolio], i, y) for r in pf.itertuples() for i, y in _starts(r.starts)]
    t["Funded Projects"] = Table(pd.DataFrame(st, columns=["Selection method", "Project ID", "Start year"]), "Projects each method funds and the year they start.")
    s = _read("cap_sensitivity")
    lab = {"capex pool -200m a year": "Budget -$200m", "capex pool -100m a year": "Budget -$100m", "capex pool +100m a year": "Budget +$100m",
           "capex pool +200m a year": "Budget +$200m", "capex pool +400m a year": "Budget +$400m",
           "WACC -1 pt": "WACC -1 point", "WACC +1 pt": "WACC +1 point", "WACC +2 pt": "WACC +2 points"}
    t["Sensitivity"] = Table(pd.DataFrame({"What changes": s["portfolio"].map(lab), "Change order": range(1, len(s) + 1), "Change in NPV": s["npv_change"]}),
                             "Best portfolio re-solved after each change, against the base case.", {"What changes": "Change order"}, ("Change order",))
    steps = np.arange(-2, 2.01, 0.5)
    t["Discount Rate"] = Table(pd.DataFrame({"Change in WACC": [f"{x:+.1f} pt" if x else "Base" for x in steps], "WACC change": steps / 100}),
                               "Slicer that moves the discount rate; NPV is recalculated from the cash flows.", {"Change in WACC": "WACC change"}, ("WACC change",))

    t["Funding"] = Table(pd.DataFrame({"Funding": list(FUNDING.values()), "Funding order": range(1, 4)}), "How the chosen projects are paid for.",
                         {"Funding": "Funding order"}, ("Funding order",), "Funding")
    d = _read("risk_distribution")
    unit = {"leverage": "Net debt / EBITDA", "eps": "Earnings per share, $"}
    d = d[d["item"].isin(unit)]
    t["Simulated Range"] = Table(pd.DataFrame({"Fiscal year": d["fy"], "Funding": d["run"].map(FUNDING), "Simulated metric": d["item"].map(unit),
                                               **{f"P{q}": d[f"p{q}"] for q in (5, 25, 50, 75, 95)}}), "Percentiles of 10,000 simulated plans.")
    p = _read("risk_probabilities")
    t["Limit Breach"] = Table(pd.DataFrame({"Fiscal year": p["fy"], "Funding": p["run"].map(FUNDING), "Above 1.25x": p["leverage_above_1.25x"], "Above 1.5x": p["leverage_above_1.5x"]}),
                              "Share of simulated plans in which net debt / EBITDA passes the limit.")
    r = _read("risk_stress")
    liq = _read("treasury_liquidity")
    r = r.merge(liq.assign(response=liq["response"].replace("buybacks suspended", "buybacks suspended FY2027-28"))[["case", "response", "surplus"]], on=["case", "response"], validate="1:1")
    t["Stress Cases"] = Table(pd.DataFrame({"Stress case": r["case"].map(CASES), "Case order": r["case"].map({c: i for i, c in enumerate(CASES, 1)}),
                                            "Response": r["response"].map({"as planned": "Buybacks as planned", "buybacks suspended FY2027-28": "Buybacks suspended FY2027-FY2028"}),
                                            "EPS FY2027": r["eps_fy2027"], "Peak leverage": r["peak_leverage"], "Liquidity surplus": r["surplus"]}),
                              "Deterministic cases. Liquidity is over 12 months with debt markets closed.", {"Stress case": "Case order"}, ("Case order",))
    f = _read("treasury_refinancing")
    t["Refinancing"] = Table(pd.DataFrame({"Fiscal year": f["fy"], "Debt maturing": f["maturing"], "Extra interest": f["extra_interest"]}),
                             "Long-term debt falling due and the extra yearly interest from replacing it at today's rate.")

    checks = _expected(t, ctx, pf, cp)
    t["Model Checks"] = Table(checks, "Python's answer for a set of figures. The page recalculates each one in DAX and shows the difference.", {"Check": "Check order"}, ())
    for x in t.values():
        x.df = x.df.reset_index(drop=True)
    return t


WACC_SHOCK = 0.01


def _expected(t: dict[str, Table], ctx, pf, cp) -> pd.DataFrame:
    """Figures computed in Python, some from the pipeline files and some independently, to compare with DAX."""
    import dataclasses

    from ..capital.evaluate import measures
    from ..capital.inputs import load

    grp, var = _read("group_panel").set_index(["item", "fy"])["value"], _read("perf_variance")
    projects, _, _, _ = load()
    hi = dataclasses.replace(ctx, wacc=ctx.wacc + WACC_SHOCK)
    at = {p.id: measures(p, hi)["npv"] for p in projects}
    pvm = _read("perf_pvm_annual")
    gm = _read("perf_gross_margin_annual")
    prob = _read("risk_probabilities")
    plan = _read("plan_base").set_index(["scope", "item", "fy"])["value"]
    rows = [("FY2026 net sales, $m", grp["revenue", 2026] / 1e6), ("FY2031 segment sales added up, $m", plan["Group", "sales", 2031]),
            ("FY2026 change in sales, sum of drivers, $m", float(pvm[(pvm["segment"] == "Group") & (pvm["fy"] == 2026)]["change"].iloc[0])),
            ("FY2026 change in gross margin, basis points", float(gm[gm["fy"] == 2026]["bps"].sum())),
            ("FY2026 sales against first guidance, $m", float(var[(var["stage"] == "initial") & (var["fy"] == 2026)]["sales_var"].iloc[0])),
            ("NPV of all 20 projects, each at its own start year, $m", float(cp["npv"].sum())),
            ("Portfolio NPV, optimiser, $m", float(pf.set_index("portfolio").loc["optimiser", "npv"])),
            ("Portfolio NPV, ranked by IRR, $m", float(pf.set_index("portfolio").loc["ranked by irr", "npv"])),
            ("Portfolio NPV, optimiser, WACC +1 point, $m", sum(at[i] / (1 + hi.wacc) ** (y - 2027) for i, y in _starts(pf.iloc[0]["starts"]))),
            ("Chance of passing 1.25x in FY2027, debt-funded, %", 100 * float(prob[(prob["run"] == "portfolio, funded with debt") & (prob["fy"] == 2027)]["leverage_above_1.25x"].iloc[0])),
            ("Health Care sales growth in FY2027, %", plan["Health Care", "sales_growth", 2027])]
    return pd.DataFrame({"Check order": range(1, len(rows) + 1), "Check": [a for a, _ in rows], "Python": [float(b) for _, b in rows]})
