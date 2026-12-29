"""Writes the report: theme, pages and visuals as Power BI's text format (PBIR)."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .model import MEASURES, platform, tag

INK, MUTED, GRID, PLANE = "#191919", "#666666", "#e6e6e6", "#f4f5f7"
BLUE, PALE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, RED, GREY = "#257de0", "#84b9f3", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#ec4647", "#9a9a9a"
NAVY = "#0e3d7e"
BASE = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"
W, H, PAD, GAP = 1280, 720, 24, 14
THEME = "SCA.json"
BASE_THEME = "CY24SU10"


# ---------------------------------------------------------------- small builders
def lit(v) -> dict:
    s = "true" if v is True else "false" if v is False else f"'{v}'" if isinstance(v, str) else f"{v}L" if isinstance(v, int) else f"{v}D"
    return {"expr": {"Literal": {"Value": s}}}


def colour(c: str) -> dict:
    return {"solid": {"color": lit(c)}}


def props(selector=None, **kw) -> dict:
    out = {"properties": {k: v if isinstance(v, dict) else lit(v) for k, v in kw.items()}}
    return out | ({"selector": selector} if selector else {})


def field(ref: str) -> tuple[dict, str, str]:
    """'Table.Column' or '[Measure]' -> (field expression, queryRef, display name)."""
    if ref.startswith("["):
        name, kind, entity = ref[1:-1], "Measure", MEASURES
    else:
        (entity, name), kind = ref.split(".", 1), "Column"
    return {kind: {"Expression": {"SourceRef": {"Entity": entity}}, "Property": name}}, f"{entity}.{name}", name


def proj(ref: str, label: str | None = None) -> dict:
    f, query, name = field(ref)
    out = {"field": f, "queryRef": query, "nativeQueryRef": name}
    return out | ({"displayName": label} if label else {})


def among(ref: str, values, name: str) -> dict:
    entity, col = ref.split(".", 1)
    c = {"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": col}}
    raw = lambda v: {"Literal": {"Value": f"'{v}'" if isinstance(v, str) else f"{v}L"}}
    return {"name": name, "field": field(ref)[0], "type": "Categorical", "howCreated": "User", "filter": {
        "Version": 2, "From": [{"Name": "t", "Entity": entity, "Type": 0}],
        "Where": [{"Condition": {"In": {"Expressions": [c], "Values": [[raw(v)] for v in values]}}}]}}


class Page:
    def __init__(self, name: str, title: str, headline: str, sub: str, width: float = W - 2 * PAD):
        self.name, self.title, self.visuals, self.links = name, title, {}, []
        self.text("title", [(headline, 17, INK, True), (sub, 10, MUTED, False)], (PAD, 4, width, 76))

    def add(self, name, kind, box, roles=None, objects=None, title=None, sub=None, filters=(), sort=None, frame=True, alt=None):
        x, y, w, h = box
        v: dict = {"visualType": kind}
        if roles:
            v["query"] = {"queryState": {r: {"projections": [proj(*p) if isinstance(p, tuple) else proj(p) for p in ps]} for r, ps in roles.items()}}
            for r in ("Category", "Rows", "Columns"):
                for p in v["query"]["queryState"].get(r, {}).get("projections", []):
                    p["active"] = True
            if sort:
                v["query"]["sortDefinition"] = {"sort": [{"field": field(sort[0])[0], "direction": sort[1]}]}
        if objects:
            v["objects"] = objects
        box_obj: dict = {}
        if title:
            box_obj["title"] = [props(show=True, text=title)]
        if sub:
            box_obj["subTitle"] = [props(show=True, text=sub)]
        if not frame:
            box_obj |= {"background": [props(show=False)], "border": [props(show=False)]}
        if alt or title:
            box_obj["general"] = [props(altText=alt or f"{title}. {sub or ''}".strip())]
        if box_obj:
            v["visualContainerObjects"] = box_obj
        v["drillFilterOtherVisuals"] = True
        n = len(self.visuals)
        out = {"$schema": f"{BASE}/visualContainer/2.0.0/schema.json", "name": name,
               "position": {"x": x, "y": y, "z": 1000 * n, "width": w, "height": h, "tabOrder": 1000 * n}, "visual": v}
        if filters:
            out["filterConfig"] = {"filters": [among(r, vals, f"f_{name}_{i}") for i, (r, vals) in enumerate(filters)]}
        self.visuals[name] = out

    def text(self, name, runs, box, frame=False):
        paragraphs = [{"textRuns": [{"value": t, "textStyle": {"fontSize": f"{size}pt", "color": c, "fontFamily": "Segoe UI"} | ({"fontWeight": "bold"} if bold else {})}]}
                      for t, size, c, bold in runs]
        self.add(name, "textbox", box, objects={"general": [{"properties": {"paragraphs": paragraphs}}]}, frame=frame)

    def slicer(self, name, ref, default, box, label, only=None):
        entity, col = ref.split(".", 1)
        value = among(ref, [default], "x")["filter"]
        self.add(name, "slicer", box, {"Values": [ref]}, {
            "general": [{"properties": {"filter": {"filter": value}}}], "data": [props(mode="Dropdown")],
            "selection": [props(singleSelect=True)], "header": [props(show=True, text=label)]},
            filters=[only] if only else (), frame=False, alt=f"Choose: {label}")

    def isolate(self, slicer, *targets):
        self.links += [{"source": slicer, "target": t, "type": "NoFilter"} for t in targets]

    def files(self) -> dict[str, dict]:
        page = {"$schema": f"{BASE}/page/1.4.0/schema.json", "name": self.name, "displayName": self.title, "displayOption": "FitToPage", "height": H, "width": W}
        if self.links:
            page["visualInteractions"] = self.links
        return {"page.json": page} | {f"visuals/{n}/visual.json": v for n, v in self.visuals.items()}


def fills(**by_ref) -> list:
    return [props({"metadata": k}, fill=colour(c)) for k, c in by_ref.items()]


def m(name: str) -> str:
    return f"{MEASURES}.{name}"


def cells(n: int, y: float, h: float, x0: float = PAD, x1: float = W - PAD) -> list[tuple]:
    w = (x1 - x0 - GAP * (n - 1)) / n
    return [(round(x0 + i * (w + GAP), 1), y, round(w, 1), h) for i in range(n)]


def text_by(measure: str, target: str) -> dict:
    """Font colour of a table column set by a measure that returns a hex code."""
    return {"properties": {"fontColor": {"solid": {"color": {"expr": field(f"[{measure}]")[0]}}}},
            "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": target}}


# ---------------------------------------------------------------- pages
def pages(t: dict) -> list[Page]:
    from ..capital.inputs import LEVERAGE_CEILING

    grp = t["Group Financials"].df.set_index("Fiscal year")
    var = t["Sales Variance"].df.pivot(index="Fiscal year", columns="Cause", values="Variance")
    br = t["Sales Bridge"].df.groupby(["Fiscal year", "Driver"])["Change in sales"].sum()
    gm = t["Margin Bridge"].df.set_index(["Fiscal year", "Margin driver"])["Change in basis points"]
    lim = t["Limit Breach"].df.set_index(["Funding", "Fiscal year"])["Above 1.25x"]
    st = t["Stress Cases"].df.set_index(["Stress case", "Response"])
    chk = t["Model Checks"].df.set_index("Check")["Python"]
    ytd = t["Year To Date"].df.set_index("Reported unit").loc["Group"]
    refi = t["Refinancing"].df
    debt, low, plan = "Projects, new debt", "Projects, fewer buybacks", "Plan only"
    npv, irr = chk["Portfolio NPV, optimiser, $m"], chk["Portfolio NPV, ranked by IRR, $m"]
    asplan = "Buybacks as planned"
    axis_off = {"valueAxis": [props(show=False, gridlineShow=False)]}
    bar_axis = axis_off | {"categoryAxis": [props(maxMarginFactor=45)]}
    labels = {"labels": [props(show=True)]}
    out = []

    # 1 ------------------------------------------------------------ summary
    p = Page("p1_summary", "Summary", "P&G can afford its plan. New projects should not be paid for with debt alone",
             "Fiscal years end on 30 June. The projects are hypothetical, sized from P&G's published segment figures; everything else starts from SEC filings.")
    p.add("cards", "cardVisual", (PAD, 84, W - 2 * PAD, 96), {"Data": [
        ("[FY2026 net sales]", "FY2026 net sales"), ("[FY2027 plan EPS]", "FY2027 EPS, plan"), ("[FY2027 plan leverage]", "FY2027 net debt / EBITDA"),
        ("[Project portfolio NPV]", "NPV of best portfolio"), ("[FY2027 chance over limit]", f"Over {LEVERAGE_CEILING}x if debt-funded"),
        ("[Liquidity surplus, plan]", "12-month liquidity surplus")]}, frame=False, alt="Six headline figures")
    a, b, c = cells(3, 194, 262)
    d, e = cells(2, 470, 226)
    p.add("sales", "columnChart", a, {"Category": ["Fiscal Year.Year"], "Y": [("[Net sales, reported]", "Reported"), ("[Net sales, plan]", "Plan")]},
          {"dataPoint": fills(**{m("Net sales, reported"): BLUE, m("Net sales, plan"): PALE})},
          f"Net sales reach ${grp.loc[2031, 'Net sales'] / 1000:.0f}bn by FY2031", "$ million", [("Fiscal Year.Fiscal year", range(2023, 2032))])
    p.add("eps", "columnChart", b, {"Category": ["Fiscal Year.Year"], "Y": [("[EPS, reported]", "Reported"), ("[EPS, plan]", "Plan")]},
          {"dataPoint": fills(**{m("EPS, reported"): BLUE, m("EPS, plan"): PALE})},
          f"EPS grows from ${grp.loc[2026, 'Diluted EPS']:.2f} to ${grp.loc[2031, 'Diluted EPS']:.2f}", "Diluted, $ per share", [("Fiscal Year.Fiscal year", range(2023, 2032))])
    p.add("breach", "clusteredColumnChart", c, {"Category": ["Fiscal Year.Year"], "Series": ["Funding.Funding"], "Y": ["[Chance of passing the limit]"]},
          None, "Paying with debt doubles the leverage risk", f"Chance that net debt / EBITDA passes {LEVERAGE_CEILING}x")
    p.text("findings", [
        ("What the analysis says", 12, INK, True),
        (f"•  FY2026 sales beat the first budget by ${var.loc[2026].sum():,.0f}m only because of currency. Organic growth fell ${-var.loc[2026, 'Organic growth']:,.0f}m short.", 10, INK, False),
        (f"•  Margin is the FY2027 risk: Q1 earned {ytd['Q1 pre-tax margin, %']:.1f}% before tax, and the other quarters need {ytd['Margin still needed, %']:.1f}% against {ytd['Same months last year, %']:.1f}% a year earlier.", 10, INK, False),
        (f"•  Choosing projects with an optimiser is worth ${npv - irr:,.0f}m more NPV than ranking them by IRR, with the same budget.", 10, INK, False),
        (f"•  Funding them with debt passes the limit in {lim[debt, 2027]:.0%} of cases in FY2027. Trimming buybacks instead gives {lim[low, 2027]:.0%}, about the same as the plan alone.", 10, INK, False),
        (f"•  With debt markets closed for a year, P&G keeps a ${st.loc[('Plan', asplan), 'Liquidity surplus'] / 1000:.1f}bn surplus. A price war removes it unless buybacks stop.", 10, INK, False)], d, frame=True)
    p.add("stress", "clusteredBarChart", e, {"Category": ["Stress Cases.Stress case"], "Y": ["[Stress EPS]"]}, bar_axis | labels | {"dataPoint": [props(defaultColor=colour(BLUE))]},
          "Three stresses together take FY2027 EPS below $5", "Diluted EPS, $ per share, buybacks as planned",
          [("Stress Cases.Response", [asplan])], ("Stress Cases.Stress case", "Ascending"))
    out.append(p)

    # 2 ------------------------------------------------------------ performance
    p = Page("p2_performance", "Performance", f"Currency explains {br[2026, 'Currency'] / br[2026].sum():.0%} of FY2026 sales growth",
             "The budget is the midpoint of the guidance P&G gave before each year started.", 810)
    p.slicer("year", "Fiscal Year.Year", "FY2026", (850, 12, 190, 62), "Fiscal year", ("Fiscal Year.Fiscal year", range(2023, 2027)))
    p.add("segment", "slicer", (1052, 12, 204, 62), {"Values": ["Segment.Segment"]}, {"data": [props(mode="Dropdown")], "header": [props(show=True, text="Segment (sales bridge)")]}, frame=False, alt="Choose: segment")
    a, b = cells(2, 86, 300)
    c, d = cells(2, 400, 296)
    wf = {"sentimentColors": [props(increaseFill=colour(BLUE), decreaseFill=colour(RED), totalFill=colour(GREY))], "legend": [props(show=False)]} | axis_off | labels
    p.add("bridge", "waterfallChart", a, {"Category": ["Sales Bridge.Driver"], "Y": ["[Sales change]"]}, wf, "Change in net sales by driver", "$ million against the year before")
    p.add("margin", "waterfallChart", b, {"Category": ["Margin Bridge.Margin driver"], "Y": ["[Gross margin change]"]}, wf, "Change in gross margin by driver", "Basis points against the year before, whole group")
    p.add("variance", "columnChart", c, {"Category": ["Fiscal Year.Year"], "Series": ["Sales Variance.Cause"], "Y": ["[Sales against budget]"]}, None,
          "Organic growth has missed the first budget for three years", "Net sales less budget, $ million", [("Fiscal Year.Fiscal year", range(2017, 2027))])
    p.add("guidance", "tableEx", d, {"Values": ["Guidance.Guided metric", ("Guidance.First guidance", "First guidance"), ("Guidance.Actual, %", "Actual, %"), "Guidance.Result"]},
          {"values": [text_by("Guidance colour", "Guidance.Result")], "total": [props(totals=False)]}, "Result against the first guidance", "For the chosen year")
    p.isolate("year", "variance")
    p.isolate("segment", "margin", "variance", "guidance", "year")
    out.append(p)

    # 3 ------------------------------------------------------------ plan
    p = Page("p3_plan", "Plan", "Free cash flow covers dividends and buybacks from FY2028",
             "Base plan: organic growth of 2% in FY2027 and 3% from FY2029, segment margins held at FY2026, $5bn of buybacks a year. Refinancing at today's rates is not included.")
    a, b = cells(2, 84, 300)
    c, d = cells(2, 398, 298)
    seg = [props({"data": [{"scopeId": {"Comparison": {"ComparisonKind": 0, "Left": field("Segment.Segment")[0], "Right": {"Literal": {"Value": f"'{s}'"}}}}}]}, fill=colour(k))
           for s, k in zip(t["Segment"].df["Segment"], (BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREY))]
    p.add("segments", "columnChart", a, {"Category": ["Fiscal Year.Year"], "Series": ["Segment.Segment"], "Y": ["[Segment sales]"]}, {"dataPoint": seg},
          "Fabric & Home Care stays the largest segment", "Net sales by segment, $ million; plan from FY2027", [("Fiscal Year.Fiscal year", range(2022, 2032))])
    p.add("cash", "clusteredColumnChart", b, {"Category": ["Fiscal Year.Year"], "Y": ["[Free cash flow]", "[Dividends and buybacks]"]},
          {"dataPoint": fills(**{m("Free cash flow"): BLUE, m("Dividends and buybacks"): ORANGE})},
          "Free cash flow against shareholder payouts", "$ million; plan from FY2027", [("Fiscal Year.Fiscal year", range(2022, 2032))])
    c, d = (PAD, 398, 540, 298), (PAD + 540 + GAP, 398, W - 2 * PAD - 540 - GAP, 298)
    p.add("growth", "tableEx", c, {"Values": ["Segment.Segment"] + [(f"[Growth FY{y}]", f"FY{y}") for y in range(2027, 2032)]},
          {"total": [props(totals=True, label="Group")]}, "Health Care leads growth, helped by the Thorne acquisition", "Net sales growth by segment", sort=("Segment.Segment", "Ascending"))
    p.add("tracker", "tableEx", d, {"Values": ["Year To Date.Reported unit", ("Year To Date.Q1 sales growth, %", "Q1 growth"), ("Year To Date.Growth still needed, %", "Growth needed"),
                                               ("Year To Date.Q1 pre-tax margin, %", "Q1 margin"), ("Year To Date.Margin still needed, %", "Margin needed"),
                                               ("Year To Date.Same months last year, %", "Last year")]},
          {"total": [props(totals=False)]}, "FY2027 so far: sales are ahead, margin has to stop falling", "What Q2 to Q4 must deliver, %. Last year is the margin in the same months")
    out.append(p)

    # 4 ------------------------------------------------------------ capital
    p = Page("p4_capital", "Capital allocation", f"The optimiser finds ${npv - irr:,.0f}m more value than an IRR ranking",
             "HYPOTHETICAL projects. All methods face the same capital budget, debt limit and strategic rules. NPV is recalculated live.", 810)
    p.slicer("method", "Selection Method.Selection method", "Optimiser", (850, 12, 220, 62), "Selection method")
    p.slicer("rate", "Discount Rate.Change in WACC", "Base", (1082, 12, 174, 62), "Change in WACC")
    p.add("cards", "cardVisual", (PAD, 84, 760, 96), {"Data": [("[Funded NPV, $bn]", "Portfolio NPV"), ("[Funded investment, $bn]", "Investment"), ("[Projects funded]", "Projects funded"), ("[Discount rate]", "Discount rate")]},
          frame=False, alt="Portfolio figures for the chosen method and discount rate")
    p.add("projects", "tableEx", (PAD, 194, 760, 502), {"Values": [("Projects.Project", "Project"), ("Projects.Type", "Type"), "[Start]", ("[Investment]", "Investment, $m"), ("[Project NPV]", "NPV, $m"),
                                                                    "[IRR]", ("[Profitability index]", "Profitability"), ("Projects.Payback, years", "Payback, years")]},
          {"total": [props(totals=False)], "grid": [props(rowPadding=0)], "values": [props(fontSize=9.0)]}, "Projects and the year each one starts", "NPV at the project's own start year", sort=("[Project NPV]", "Descending"))
    p.add("methods", "clusteredBarChart", (798, 84, 458, 240), {"Category": ["Selection Method.Selection method"], "Y": ["[Funded NPV]"]}, bar_axis | labels | {"dataPoint": [props(defaultColor=colour(BLUE))]},
          "Portfolio NPV by selection method", "$ million at the chosen discount rate", sort=("[Funded NPV]", "Descending"))
    p.add("sensitivity", "clusteredBarChart", (798, 338, 458, 358), {"Category": ["Sensitivity.What changes"], "Y": ["[Effect on NPV]"]}, bar_axis | labels | {"dataPoint": [props(defaultColor=colour(BLUE))]},
          "The cost of capital matters more than the budget", "Change in best NPV, $ million. Budget changes are per year", sort=("Sensitivity.What changes", "Ascending"))
    p.isolate("method", "methods", "sensitivity")
    p.isolate("rate", "sensitivity")
    out.append(p)

    # 5 ------------------------------------------------------------ risk
    p = Page("p5_risk", "Risk and treasury", f"Debt funding breaks the {LEVERAGE_CEILING}x limit in over {int(min(lim[debt, y] for y in (2027, 2028, 2029)) * 10) * 10}% of cases in FY2027-FY2029",
             "10,000 simulated plans using the size and correlation of P&G's own results since FY2018. Project returns are not counted.", 890)
    p.slicer("funding", "Funding.Funding", debt, (930, 12, 326, 62), "How the projects are funded")
    a, b, c = cells(3, 84, 300)
    d, e = cells(2, 398, 298)
    p.add("fan", "lineChart", a, {"Category": ["Fiscal Year.Year"], "Y": [("[Leverage P95]", "95th"), ("[Leverage P75]", "75th"), ("[Leverage P50]", "Median"), ("[Leverage P25]", "25th"), ("[Leverage P5]", "5th"), ("[Leverage limit]", "Limit")]},
          {"dataPoint": fills(**{m("Leverage P95"): PALE, m("Leverage P75"): BLUE, m("Leverage P50"): NAVY, m("Leverage P25"): BLUE, m("Leverage P5"): PALE, m("Leverage limit"): RED}),
           "lineStyles": [props({"metadata": m("Leverage limit")}, lineStyle="dashed")]}, "Net debt / EBITDA, simulated range", "Percentiles of 10,000 paths")
    p.add("epsfan", "lineChart", b, {"Category": ["Fiscal Year.Year"], "Y": [("[EPS P95]", "95th"), ("[EPS P50]", "Median"), ("[EPS P5]", "5th")]},
          {"dataPoint": fills(**{m("EPS P95"): PALE, m("EPS P50"): NAVY, m("EPS P5"): PALE})}, "Diluted EPS, simulated range", "$ per share")
    p.add("refi", "columnChart", c, {"Category": ["Fiscal Year.Year"], "Y": ["[Debt maturing]"]}, {"dataPoint": [props(defaultColor=colour(BLUE))], "legend": [props(show=False)]} | axis_off | labels,
          f"${refi['Debt maturing'].sum() / 1000:.1f}bn of debt must be refinanced by FY2031", f"$ million maturing. At today's rate it adds ${refi['Extra interest'].iloc[-1]:,.0f}m of yearly interest")
    p.add("stress", "tableEx", d, {"Values": ["Stress Cases.Stress case", ("[EPS, buybacks as planned]", "EPS FY2027"), ("[Peak leverage, buybacks as planned]", "Peak leverage"), ("[Peak leverage, buybacks suspended]", "If buybacks stop")]}, {"total": [props(totals=False)]},
          "Pausing buybacks limits the damage to the balance sheet", "Peak leverage is the highest net debt / EBITDA in FY2027-FY2031", sort=("Stress Cases.Stress case", "Ascending"))
    p.add("liquidity", "clusteredBarChart", e, {"Category": ["Stress Cases.Stress case"], "Series": ["Stress Cases.Response"], "Y": ["[Liquidity surplus]"]}, bar_axis | labels,
          "Only a combined stress leaves a real funding gap", "12-month surplus with debt markets closed, $ million", sort=("Stress Cases.Stress case", "Ascending"))
    p.isolate("funding", "refi", "stress", "liquidity")
    out.append(p)

    # 6 ------------------------------------------------------------ checks
    p = Page("p6_checks", "Model checks", "Every figure here is computed twice: in Python and in this report",
             "If a row says CHECK, the data or a measure has changed on one side only.")
    p.add("cards", "cardVisual", (PAD, 84, 300, 96), {"Data": [("[Checks passed]", "Checks that match")]}, frame=False, alt="Number of checks that match")
    p.add("table", "tableEx", (PAD, 194, W - 2 * PAD, 372), {"Values": ["Model Checks.Check", "[Python result]", "[DAX result]", "[Difference]", "[Status]"]},
          {"values": [text_by("Status colour", m("Status"))], "total": [props(totals=False)]}, "Python against DAX", "Match means within 0.01", sort=("Model Checks.Check", "Ascending"))
    p.text("method", [
        ("Definitions", 12, INK, True),
        ("•  EBITDA is pre-tax income plus net interest plus depreciation and amortisation. Net debt is total debt less cash.", 10.5, INK, False),
        ("•  Reported EPS includes one-off items. Core EPS, which leaves them out, is used only to compare results with guidance.", 10.5, INK, False),
        ("•  Sources, assumptions and code: github.com/Rasec01/strategic-capital-allocation", 10.5, INK, False)], (PAD, 580, W - 2 * PAD, 116), frame=True)
    out.append(p)
    return out


def theme() -> dict:
    solid = lambda c: {"solid": {"color": c}}
    axis = {"fontSize": 9, "labelColor": solid(MUTED), "fontFamily": "Segoe UI", "showAxisTitle": False}
    chart = {"*": {"categoryAxis": [axis], "valueAxis": [axis | {"gridlineColor": solid(GRID), "gridlineShow": True, "labelDisplayUnits": 1}],
                   "legend": [{"show": True, "position": "Top", "fontSize": 9, "labelColor": solid(MUTED), "showTitle": False}],
                   "labels": [{"fontSize": 9, "color": solid(INK), "labelDisplayUnits": 1}]}}
    table = {"grid": [{"gridHorizontal": True, "gridHorizontalColor": solid(GRID), "gridVertical": False, "rowPadding": 3, "outlineColor": solid(GRID)}],
             "columnHeaders": [{"fontSize": 9, "bold": True, "fontColor": solid(MUTED), "backColor": solid("#ffffff"), "wordWrap": True}],
             "values": [{"fontSize": 9.5, "fontColorPrimary": solid(INK), "fontColorSecondary": solid(INK), "backColorPrimary": solid("#ffffff"), "backColorSecondary": solid("#ffffff")}]}
    return {
        "name": "Strategic capital allocation", "$schema": "https://raw.githubusercontent.com/microsoft/powerbi-desktop-samples/main/Report%20Theme%20JSON%20Schema/reportThemeSchema-2.160.json",
        "dataColors": [BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, "#6a4ce2", RED], "background": "#ffffff", "foreground": INK, "tableAccent": BLUE,
        "good": "#006c10", "neutral": YELLOW, "bad": "#dc3c3d",
        "textClasses": {"title": {"fontFace": "Segoe UI Semibold", "fontSize": 12, "color": INK}, "label": {"fontFace": "Segoe UI", "fontSize": 9, "color": MUTED},
                        "callout": {"fontFace": "Segoe UI Semibold", "fontSize": 22, "color": INK}, "header": {"fontFace": "Segoe UI Semibold", "fontSize": 11, "color": INK}},
        "visualStyles": {
            "*": {"*": {"title": [{"fontSize": 12, "fontFamily": "Segoe UI Semibold", "fontColor": solid(INK), "titleWrap": True}],
                        "subTitle": [{"fontSize": 9.5, "fontFamily": "Segoe UI", "fontColor": solid(MUTED), "titleWrap": True}],
                        "background": [{"show": True, "color": solid("#ffffff"), "transparency": 0}], "border": [{"show": True, "color": solid(GRID), "radius": 6}],
                        "padding": [{"top": 8, "bottom": 6, "left": 10, "right": 10}], "visualHeader": [{"show": True}]}},
            "page": {"*": {"background": [{"color": solid(PLANE), "transparency": 0}], "outspace": [{"color": solid(PLANE), "transparency": 0}]}},
            **{k: chart for k in ("columnChart", "clusteredColumnChart", "clusteredBarChart", "lineChart", "waterfallChart")},
            "tableEx": {"*": table}, "pivotTable": {"*": table},
            "cardVisual": {"*": {"value": [{"fontSize": 20, "fontFamily": "Segoe UI Semibold", "fontColor": solid(INK), "labelDisplayUnits": 1}],
                                 "label": [{"fontSize": 9.5, "fontColor": solid(MUTED), "textWrap": True, "position": "belowValue"}],
                                 "outline": [{"show": True, "lineColor": solid(GRID), "weight": 1}], "fillCustom": [{"show": True, "fillColor": solid("#ffffff")}],
                                 "padding": [{"paddingUniform": 8}]}},
            "slicer": {"*": {"header": [{"textSize": 9, "fontColor": solid(MUTED)}], "items": [{"textSize": 10, "fontColor": solid(INK), "background": solid("#ffffff")}]}}}}


def write(folder: Path, model_folder: str, tables: dict, base_theme: str) -> None:
    dump = lambda p, x: (p.parent.mkdir(parents=True, exist_ok=True), p.write_text(json.dumps(x, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"))
    d = folder / "definition"
    folder.mkdir(parents=True)
    dump(folder / "definition.pbir", {"version": "4.0", "datasetReference": {"byPath": {"path": f"../{model_folder}"}}})
    (folder / ".platform").write_text(platform("Report", folder.name.removesuffix(".Report")), encoding="utf-8", newline="\n")
    dump(d / "version.json", {"$schema": f"{BASE}/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    dump(d / "report.json", {
        "$schema": f"{BASE}/report/1.3.0/schema.json",
        "themeCollection": {"baseTheme": {"name": BASE_THEME, "reportVersionAtImport": "5.61", "type": "SharedResources"},
                            "customTheme": {"name": THEME, "reportVersionAtImport": "5.61", "type": "RegisteredResources"}},
        "layoutOptimization": "None",
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources", "items": [{"name": BASE_THEME, "path": f"BaseThemes/{BASE_THEME}.json", "type": "BaseTheme"}]},
                             {"name": "RegisteredResources", "type": "RegisteredResources", "items": [{"name": THEME, "path": THEME, "type": "CustomTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "exportDataMode": "AllowSummarized", "defaultDrillFilterOtherVisuals": True, "useEnhancedTooltips": True}})
    base = folder / "StaticResources" / "SharedResources" / "BaseThemes" / f"{BASE_THEME}.json"
    base.parent.mkdir(parents=True)
    base.write_text(base_theme, encoding="utf-8", newline="\n")
    dump(folder / "StaticResources" / "RegisteredResources" / THEME, theme())
    ps = pages(tables)
    dump(d / "pages" / "pages.json", {"$schema": f"{BASE}/pagesMetadata/1.0.0/schema.json", "pageOrder": [p.name for p in ps], "activePageName": ps[0].name})
    for p in ps:
        for name, x in p.files().items():
            dump(d / "pages" / p.name / name, x)
