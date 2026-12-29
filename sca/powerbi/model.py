"""Writes the semantic model (tables, relationships, DAX measures) as TMDL text files."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import pandas as pd

from .tables import Table

NS = uuid.UUID("6f1a2f0e-5c1b-4d0b-9a55-2b8f3f5b7c11")
MEASURES = "_Measures"
RELATIONSHIPS = [  # many side -> one side
    ("Group Financials", "Fiscal year", "Fiscal Year"), ("Segment Financials", "Fiscal year", "Fiscal Year"), ("Segment Financials", "Segment", "Segment"),
    ("Sales Bridge", "Fiscal year", "Fiscal Year"), ("Sales Bridge", "Segment", "Segment"), ("Margin Bridge", "Fiscal year", "Fiscal Year"),
    ("Sales Variance", "Fiscal year", "Fiscal Year"), ("Guidance", "Fiscal year", "Fiscal Year"), ("Projects", "Segment", "Segment"),
    ("Project Cash Flows", "Project ID", "Projects"), ("Funded Projects", "Project ID", "Projects"), ("Funded Projects", "Selection method", "Selection Method"),
    ("Simulated Range", "Fiscal year", "Fiscal Year"), ("Simulated Range", "Funding", "Funding"), ("Limit Breach", "Fiscal year", "Fiscal Year"),
    ("Limit Breach", "Funding", "Funding"), ("Refinancing", "Fiscal year", "Fiscal Year")]
FY = "'Fiscal Year'[Fiscal year]"
M, BN, EPS, PCT, X = "#,0", r"\$#,0.0\b\n", r"\$0.00", "0.0%", r"0.00\x"


def _dax(wacc: float, terminal_growth: float, first_start: int, limit: float) -> list[tuple[str, str, str, str, str]]:
    """name, folder, format, description, expression"""
    lev = lambda p: f"CALCULATE(AVERAGE('Simulated Range'[{p}]), 'Simulated Range'[Simulated metric] = \"Net debt / EBITDA\")"
    eps = lambda p: f"CALCULATE(AVERAGE('Simulated Range'[{p}]), 'Simulated Range'[Simulated metric] = \"Earnings per share, $\")"
    s = lambda c, t="Group Financials": f"SUM('{t}'[{c}])"
    return [
        ("Net sales", "Group", M, "Net sales, $ million.", s("Net sales")),
        ("Net sales, reported", "Group", M, "Net sales in reported years.", "CALCULATE([Net sales], KEEPFILTERS('Fiscal Year'[Period] = \"Actual\"))"),
        ("Net sales, plan", "Group", M, "Net sales in plan years.", "CALCULATE([Net sales], KEEPFILTERS('Fiscal Year'[Period] = \"Plan\"))"),
        ("Sales growth", "Group", PCT, "Change in net sales on the year before.", f"""
VAR _PriorYear = MAX({FY}) - 1
VAR _PriorSales = CALCULATE([Net sales], REMOVEFILTERS('Fiscal Year'), {FY} = _PriorYear)
RETURN DIVIDE([Net sales] - _PriorSales, _PriorSales)"""),
        ("Pre-tax margin", "Group", PCT, "Pre-tax income as a share of net sales.", f"DIVIDE({s('Pre-tax income')}, [Net sales])"),
        ("Diluted EPS", "Group", EPS, "Diluted earnings per share for one fiscal year.", f"IF(HASONEVALUE({FY}), {s('Diluted EPS')})"),
        ("EPS, reported", "Group", EPS, "Diluted EPS in reported years.", "CALCULATE([Diluted EPS], KEEPFILTERS('Fiscal Year'[Period] = \"Actual\"))"),
        ("EPS, plan", "Group", EPS, "Diluted EPS in plan years.", "CALCULATE([Diluted EPS], KEEPFILTERS('Fiscal Year'[Period] = \"Plan\"))"),
        ("Free cash flow", "Group", M, "Operating cash flow less capital spending, $ million.", s("Free cash flow")),
        ("Dividends and buybacks", "Group", M, "Cash paid to shareholders, $ million.", f"{s('Dividends')} + {s('Buybacks')}"),
        ("Leverage", "Group", X, "Net debt / EBITDA. EBITDA is pre-tax income plus net interest plus depreciation and amortisation.",
         f"IF(HASONEVALUE({FY}), DIVIDE({s('Net debt')}, {s('EBITDA')}))"),
        ("Segment sales", "Segments", M, "Net sales by segment, $ million.", s("Sales", "Segment Financials")),
        ("Segment sales growth", "Segments", PCT, "Change in segment sales on the year before.", f"""
VAR _PriorYear = MAX({FY}) - 1
VAR _PriorSales = CALCULATE([Segment sales], REMOVEFILTERS('Fiscal Year'), {FY} = _PriorYear)
RETURN DIVIDE([Segment sales] - _PriorSales, _PriorSales)"""),
        ("Segment pre-tax margin", "Segments", PCT, "Segment pre-tax income as a share of segment sales.",
         f"DIVIDE({s('Segment pre-tax income', 'Segment Financials')}, [Segment sales])"),
        *[(f"Growth FY{y}", "Segments", PCT, f"Segment sales growth in FY{y}.", f"CALCULATE([Segment sales growth], {FY} = {y})") for y in range(2027, 2032)],
        ("Sales change", "Performance", "+#,0;-#,0;0", "Change in net sales by driver, $ million.", s("Change in sales", "Sales Bridge")),
        ("Gross margin change", "Performance", "+0;-0;0", "Change in gross margin by driver, basis points.", s("Change in basis points", "Margin Bridge")),
        ("Sales against budget", "Performance", "+#,0;-#,0;0", "Net sales less the midpoint of the first guidance, $ million.", s("Variance", "Sales Variance")),
        ("Discount rate", "Capital", "0.00%", "WACC plus the change chosen in the slicer.", f"{wacc} + SELECTEDVALUE('Discount Rate'[WACC change], 0)"),
        ("Project NPV", "Capital", "#,0", "NPV at the project's own start year, $ million, recalculated from the cash flows.", f"""
VAR Rate = [Discount rate]
RETURN
    SUMX(
        'Project Cash Flows',
        ('Project Cash Flows'[Cash flow] + DIVIDE('Project Cash Flows'[Perpetuity cash flow], Rate - {terminal_growth}))
            / (1 + Rate) ^ 'Project Cash Flows'[Project year]
    )"""),
        ("Funded NPV", "Capital", "#,0", f"NPV of the funded projects discounted to FY{first_start}, $ million. Shows the optimiser when no method is chosen.", f"""
VAR Rate = [Discount rate]
VAR Method = SELECTEDVALUE('Selection Method'[Selection method], "Optimiser")
RETURN
    SUMX(
        CALCULATETABLE('Funded Projects', 'Selection Method'[Selection method] = Method),
        VAR ThisProject = 'Funded Projects'[Project ID]
        VAR ThisStart = 'Funded Projects'[Start year]
        RETURN
            CALCULATE([Project NPV], REMOVEFILTERS('Selection Method'), 'Projects'[Project ID] = ThisProject)
                / (1 + Rate) ^ (ThisStart - {first_start})
    )"""),
        ("Funded investment", "Capital", "#,0", "Total spending on the funded projects, $ million.", """
VAR Method = SELECTEDVALUE('Selection Method'[Selection method], "Optimiser")
RETURN
    SUMX(
        CALCULATETABLE('Funded Projects', 'Selection Method'[Selection method] = Method),
        RELATED('Projects'[Investment])
    )"""),
        ("Funded NPV, $bn", "Capital", r"\$0.00\b\n", "Funded NPV in $ billion, for cards.", "[Funded NPV] / 1000"),
        ("Funded investment, $bn", "Capital", r"\$0.00\b\n", "Funded investment in $ billion, for cards.", "[Funded investment] / 1000"),
        ("Projects funded", "Capital", "0", "Number of projects the method funds.", """
VAR Method = SELECTEDVALUE('Selection Method'[Selection method], "Optimiser")
RETURN CALCULATE(COUNTROWS('Funded Projects'), 'Selection Method'[Selection method] = Method)"""),
        ("Start", "Capital", "", "Year the project starts, or 'Not funded'.", """
VAR Method = SELECTEDVALUE('Selection Method'[Selection method], "Optimiser")
VAR FirstYear = CALCULATE(MIN('Funded Projects'[Start year]), 'Selection Method'[Selection method] = Method)
RETURN IF(HASONEVALUE('Projects'[Project ID]), IF(ISBLANK(FirstYear), "Not funded", "FY" & FirstYear))"""),
        ("Investment", "Capital", "#,0", "Project investment, $ million.", s("Investment", "Projects")),
        ("IRR", "Capital", PCT, "Internal rate of return of one project.", "IF(HASONEVALUE('Projects'[Project ID]), MAX('Projects'[IRR]))"),
        ("Profitability index", "Capital", "0.00", "Present value of cash inflows per $ invested, one project.", "IF(HASONEVALUE('Projects'[Project ID]), MAX('Projects'[Profitability index]))"),
        ("Effect on NPV", "Capital", "+#,0;-#,0;0", "Change in the best portfolio's NPV, $ million.", s("Change in NPV", "Sensitivity")),
        *[(f"Leverage P{q}", "Risk", X, f"{q}th percentile of net debt / EBITDA.", lev(f"P{q}")) for q in (5, 25, 50, 75, 95)],
        ("Leverage limit", "Risk", X, "Policy limit used in the optimisation (assumption).", f"IF(NOT ISBLANK([Leverage P50]), {limit})"),
        *[(f"EPS P{q}", "Risk", EPS, f"{q}th percentile of diluted EPS.", eps(f"P{q}")) for q in (5, 50, 95)],
        ("Chance of passing the limit", "Risk", "0%", "Share of simulated paths in which net debt / EBITDA passes 1.25x.", "AVERAGE('Limit Breach'[Above 1.25x])"),
        ("Stress EPS", "Risk", EPS, "FY2027 diluted EPS in the stress case.", "AVERAGE('Stress Cases'[EPS FY2027])"),
        ("Peak leverage", "Risk", X, "Highest net debt / EBITDA in FY2027-FY2031.", "AVERAGE('Stress Cases'[Peak leverage])"),
        ("EPS, buybacks as planned", "Risk", EPS, "FY2027 diluted EPS with buybacks as planned.", "CALCULATE([Stress EPS], 'Stress Cases'[Response] = \"Buybacks as planned\")"),
        ("Peak leverage, buybacks as planned", "Risk", X, "Peak leverage with buybacks as planned.", "CALCULATE([Peak leverage], 'Stress Cases'[Response] = \"Buybacks as planned\")"),
        ("Peak leverage, buybacks suspended", "Risk", X, "Peak leverage with buybacks paused from January 2027 to June 2028.",
         "CALCULATE([Peak leverage], 'Stress Cases'[Response] = \"Buybacks paused from January 2027\")"),
        ("Liquidity surplus", "Risk", "#,0;-#,0", "Cash, free cash flow and credit lines less all needs over 12 months with markets closed, $ million.", "AVERAGE('Stress Cases'[Liquidity surplus])"),
        ("Debt maturing", "Risk", M, "Long-term debt falling due, $ million.", s("Debt maturing", "Refinancing")),
        ("Extra interest", "Risk", "#,0", "Extra yearly interest from refinancing at today's rate, $ million.", s("Extra interest", "Refinancing")),
        ("FY2026 net sales", "Headlines", BN, "Reported net sales, $ billion.", f"CALCULATE([Net sales], {FY} = 2026) / 1000"),
        ("FY2027 plan EPS", "Headlines", EPS, "Diluted EPS in the base plan.", f"CALCULATE([Diluted EPS], {FY} = 2027)"),
        ("FY2027 plan leverage", "Headlines", X, "Net debt / EBITDA in the base plan.", f"CALCULATE([Leverage], {FY} = 2027)"),
        ("Project portfolio NPV", "Headlines", BN, "Optimiser's portfolio at the base WACC, $ billion. Hypothetical projects.",
         "CALCULATE([Funded NPV], 'Selection Method'[Selection method] = \"Optimiser\", REMOVEFILTERS('Discount Rate')) / 1000"),
        ("FY2027 chance over limit", "Headlines", "0%", "Chance that net debt / EBITDA passes 1.25x if the projects are funded with debt.",
         f"CALCULATE([Chance of passing the limit], {FY} = 2027, 'Funding'[Funding] = \"Projects, new debt\")"),
        ("Liquidity surplus, plan", "Headlines", BN, "12-month surplus with debt markets closed, $ billion.",
         "CALCULATE([Liquidity surplus], 'Stress Cases'[Stress case] = \"Plan\", 'Stress Cases'[Response] = \"Buybacks as planned\") / 1000"),
        ("Python result", "Checks", "#,0.00", "Figure computed by the Python pipeline.", s("Python", "Model Checks")),
        ("DAX result", "Checks", "#,0.00", "The same figure computed by this model.", f"""
SWITCH(
    SELECTEDVALUE('Model Checks'[Check order]),
    1, CALCULATE([Net sales], {FY} = 2026),
    2, CALCULATE([Segment sales], {FY} = 2031),
    3, CALCULATE([Sales change], {FY} = 2026),
    4, CALCULATE([Gross margin change], {FY} = 2026),
    5, CALCULATE([Sales against budget], {FY} = 2026),
    6, CALCULATE([Project NPV], 'Discount Rate'[WACC change] = 0),
    7, CALCULATE([Funded NPV], 'Selection Method'[Selection method] = "Optimiser", 'Discount Rate'[WACC change] = 0),
    8, CALCULATE([Funded NPV], 'Selection Method'[Selection method] = "Ranked by IRR", 'Discount Rate'[WACC change] = 0),
    9, CALCULATE([Funded NPV], 'Selection Method'[Selection method] = "Optimiser", 'Discount Rate'[WACC change] = 0.01),
    10, 100 * [FY2027 chance over limit],
    11, 100 * CALCULATE([Segment sales growth], 'Segment'[Segment] = "Health Care", {FY} = 2027)
)"""),
        ("Difference", "Checks", "0.00", "DAX less Python.", "[DAX result] - [Python result]"),
        ("Status", "Checks", "", "Match when the two agree to within 0.01.", "IF(HASONEVALUE('Model Checks'[Check order]), IF(ABS([Difference]) < 0.01, \"Match\", \"CHECK\"))"),
        ("Status colour", "Checks", "", "Text colour for the status column.", "IF([Status] = \"Match\", \"#006c10\", \"#dc3c3d\")"),
        ("Checks passed", "Checks", "", "How many checks match.",
         "COUNTROWS(FILTER(VALUES('Model Checks'[Check order]), [Status] = \"Match\")) + 0 & \" of \" & COUNTROWS('Model Checks')"),
        ("Guidance colour", "Performance", "", "Text colour for the result against guidance.",
         "IF(SELECTEDVALUE('Guidance'[Guided metric]) = \"Capital spending, % of sales\", \"#191919\", SWITCH(SELECTEDVALUE('Guidance'[Result]), \"Above range\", \"#006c10\", \"Below range\", \"#dc3c3d\", \"#191919\"))"),
    ]


def tag(*parts: str) -> str:
    return str(uuid.uuid5(NS, "|".join(parts)))


def q(name: str) -> str:
    return name if name.replace("_", "").isalnum() else "'" + name.replace("'", "''") + "'"


def _kind(s: pd.Series) -> str:
    return "string" if not pd.api.types.is_numeric_dtype(s) else "int64" if pd.api.types.is_integer_dtype(s) else "double"


def _cell(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "null"
    if isinstance(v, str):
        return '"' + v.replace('"', '""') + '"'
    return str(int(v)) if float(v).is_integer() else f"{round(float(v), 8):.12g}"


def _format(col: str, kind: str) -> str:
    if col.startswith(("Fiscal year", "Start year")) or "order" in col:
        return "0"
    if col in ("IRR", "Above 1.25x", "Above 1.5x"):
        return "0.0%"
    if col == "WACC change":
        return "0.0%"
    if "EPS" in col or col in ("P5", "P25", "P50", "P75", "P95", "Profitability index", "Peak leverage"):
        return "0.00"
    return "0.0" if ("%" in col or "years" in col) else "0" if kind == "int64" else "#,0"


def _table(name: str, t: Table) -> str:
    kinds = {c: _kind(t.df[c]) for c in t.df.columns}
    out = [f"/// {t.about}", f"table {q(name)}", f"\tlineageTag: {tag(name)}", ""]
    for c, k in kinds.items():
        out.append(f"\tcolumn {q(c)}")
        out.append(f"\t\tdataType: {k}")
        if c in t.hidden:
            out.append("\t\tisHidden")
        if c == t.key:
            out.append("\t\tisKey")
        if k != "string":
            out.append(f"\t\tformatString: {_format(c, k)}")
        out += [f"\t\tlineageTag: {tag(name, c)}", "\t\tsummarizeBy: none", f"\t\tsourceColumn: {c}"]
        if t.sort and c in t.sort:
            out.append(f"\t\tsortByColumn: {q(t.sort[c])}")
        out.append("")
    mtype = {"string": "text", "int64": "Int64.Type", "double": "number"}
    cols = ", ".join(f'#"{c}" = {mtype[k]}' for c, k in kinds.items())
    out += [f"\tpartition {q(name)} = m", "\t\tmode: import", "\t\tsource =", "\t\t\t\tlet", "\t\t\t\t    Source = #table(", f"\t\t\t\t        type table [{cols}],", "\t\t\t\t        {"]
    rows = ["{" + ", ".join(_cell(v) for v in r) + "}" for r in t.df.itertuples(index=False)]
    out += [f"\t\t\t\t            {r}{',' if i < len(rows) - 1 else ''}" for i, r in enumerate(rows)]
    out += ["\t\t\t\t        }", "\t\t\t\t    )", "\t\t\t\tin", "\t\t\t\t    Source", ""]
    return "\n".join(out)


def _measures(items) -> str:
    out = ["/// All DAX measures, grouped in display folders.", f"table {MEASURES}", f"\tlineageTag: {tag(MEASURES)}", ""]
    for name, folder, fmt, about, expr in items:
        out.append(f"\t/// {about}")
        if expr.startswith("\n"):
            out.append(f"\tmeasure {q(name)} =")
            out += ["\t\t\t" + line for line in expr.strip("\n").split("\n")]
        else:
            out.append(f"\tmeasure {q(name)} = {expr}")
        if fmt:
            out.append(f"\t\tformatString: {fmt}")
        out += [f"\t\tdisplayFolder: {folder}", f"\t\tlineageTag: {tag(MEASURES, name)}", ""]
    out += ["\tcolumn Placeholder", "\t\tdataType: string", "\t\tisHidden", f"\t\tlineageTag: {tag(MEASURES, 'Placeholder')}", "\t\tsummarizeBy: none", "\t\tsourceColumn: Placeholder", "",
            f"\tpartition {MEASURES} = m", "\t\tmode: import", "\t\tsource =", "\t\t\t\tlet", "\t\t\t\t    Source = #table(type table [Placeholder = text], {})",
            "\t\t\t\tin", "\t\t\t\t    Source", ""]
    return "\n".join(out)


def write(folder: Path, tables: dict[str, Table], measures) -> None:
    d = folder / "definition"
    (d / "tables").mkdir(parents=True)
    w = lambda p, s: p.write_text(s, encoding="utf-8", newline="\n")
    w(folder / "definition.pbism", json.dumps({"version": "4.1", "settings": {}}, indent=2) + "\n")
    w(folder / ".platform", platform("SemanticModel", folder.name.removesuffix(".SemanticModel")))
    w(d / "database.tmdl", "database\n\tcompatibilityLevel: 1601\n")
    names = [MEASURES, *tables]
    w(d / "model.tmdl", "\n".join([
        "model Model", "\tculture: en-US", "\tdefaultPowerBIDataSourceVersion: powerBI_V3", "\tdiscourageImplicitMeasures", "\tsourceQueryCulture: en-US",
        "\tdataAccessOptions", "\t\tlegacyRedirects", "\t\treturnErrorValuesAsNull", "", "annotation __PBI_TimeIntelligenceEnabled = 0", "",
        f"annotation PBI_QueryOrder = {json.dumps(names)}", "", *[f"ref table {q(n)}" for n in names], ""]))
    rel = []
    for many, col, one in RELATIONSHIPS:
        key = tables[one].key
        rel += [f"relationship {tag('rel', many, one)}", f"\tfromColumn: {q(many)}.{q(col)}", f"\ttoColumn: {q(one)}.{q(key)}", ""]
    w(d / "relationships.tmdl", "\n".join(rel))
    w(d / "tables" / f"{MEASURES}.tmdl", _measures(measures))
    for n, t in tables.items():
        w(d / "tables" / f"{n}.tmdl", _table(n, t))


def platform(kind: str, name: str) -> str:
    return json.dumps({"$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
                       "metadata": {"type": kind, "displayName": name}, "config": {"version": "2.0", "logicalId": tag("platform", kind, name)}}, indent=2) + "\n"


def measures() -> list:
    from ..capital.inputs import LEVERAGE_CEILING, START_YEARS, load
    from ..capital.projects import BOLT_ON

    _, ctx, _, _ = load()
    return _dax(ctx.wacc, BOLT_ON["terminal_growth"], START_YEARS[0], LEVERAGE_CEILING)
