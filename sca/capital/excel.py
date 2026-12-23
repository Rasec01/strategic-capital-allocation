"""Capital-project workbook with live formulas: WACC, Inputs, Cash flows, Summary, Budget.

Blue cells are inputs. Changing a start year in Summary updates portfolio value, the capex pool and leverage headroom.
Tests recalculate the workbook in LibreOffice and compare every measure with the Python engine.
"""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as L

from .evaluate import Context
from .inputs import LEVERAGE_CEILING, SPEND_YEARS, START_YEARS, Budget
from .projects import BENEFIT_GROWTH, BOLT_ON, TYPES, Project
from .wacc import SOURCES, Wacc

BLUE, BOLD, HEAD = Font(color="0000FF"), Font(bold=True), PatternFill("solid", fgColor="E8EDF4")
N = max(t["life"] for t in TYPES.values())  # last year column
ROWS = ["Sales", "EBITDA", "Depreciation", "NOPAT", "Capital spending", "Working capital", "Free cash flow",
        "Terminal value", "Total cash flow", "Invested capital", "EVA"]
BLOCK = len(ROWS) + 2
WARNING = "HYPOTHETICAL projects. P&G does not publish project-level data; sizes are scaled from its segment figures."


def _head(ws, r, values, c0=1):
    for i, v in enumerate(values):
        c = ws.cell(r, c0 + i, v)
        c.font, c.fill, c.alignment = BOLD, HEAD, Alignment(wrap_text=True, vertical="top")


def write_workbook(projects: list[Project], c: Context, b: Budget, w: Wacc, starts: dict[str, int], path: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "WACC"
    ws["A1"], ws["A1"].font = "Cost of capital", Font(bold=True, size=14)
    _head(ws, 3, ["Input", "Value", "Source"])
    for i, (k, src) in enumerate(SOURCES.items(), 4):
        ws.cell(i, 1, k.replace("_", " ").capitalize())
        x = ws.cell(i, 2, getattr(w, k))
        x.font = BLUE
        x.number_format = "0.00%" if k in ("risk_free", "erp", "credit_spread", "marginal_tax") else "#,##0.00"
        ws.cell(i, 3, src)
    r = {k: f"$B${i}" for i, k in enumerate(SOURCES, 4)}
    out = [("Equity value, $m", f"={r['share_price']}*{r['diluted_shares']}", "#,##0"),
           ("Relevered beta", f"={r['unlevered_beta']}*(1+(1-{r['marginal_tax']})*{r['debt']}/B13)", "0.000"),
           ("Cost of equity", f"={r['risk_free']}+B14*{r['erp']}", "0.00%"),
           ("Cost of debt after tax", f"=({r['risk_free']}+{r['credit_spread']})*(1-{r['marginal_tax']})", "0.00%"),
           ("WACC", f"=ROUND(B13/(B13+{r['debt']})*B15+{r['debt']}/(B13+{r['debt']})*B16,4)", "0.00%")]
    for i, (lab, f, fmt) in enumerate(out, 13):
        ws.cell(i, 1, lab).font = BOLD
        ws.cell(i, 2, f).number_format = fmt
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width, ws.column_dimensions["C"].width = 26, 13, 110

    ip = wb.create_sheet("Inputs")
    ip["A1"], ip["A1"].font = WARNING, Font(bold=True, color="C00000")
    glob = [("Tax rate (FY2026 effective)", float(c.tax)), ("Working capital per $ of new sales (FY2026 inventory / sales)", float(c.nwc_ratio)),
            ("Bolt-on price / sales (Thorne)", c.acquisition_multiple), ("Yearly growth of benefits", BENEFIT_GROWTH),
            ("Bolt-on: sales growth", BOLT_ON["growth"]), ("Bolt-on: last year at full growth", BOLT_ON["fade_from"]),
            ("Bolt-on: terminal growth", BOLT_ON["terminal_growth"]), ("Bolt-on: upkeep, % of sales", BOLT_ON["reinvestment"])]
    for i, (k, v) in enumerate(glob, 3):
        ip.cell(i, 1, k)
        ip.cell(i, 2, v).font = BLUE
    TAX, NWC, MULT, G, BG, BF, BT, BR = (f"Inputs!$B${i}" for i in range(3, 11))
    _head(ip, 12, ["Project type", "Ramp y1", "Ramp y2", "Ramp y3+", "Life, years", "Delivery risk (sd)"])
    trow = {}
    for i, (t, d) in enumerate(TYPES.items(), 13):
        ramp = list(d["ramp"]) + [d["ramp"][-1]] * (3 - len(d["ramp"]))
        for j, v in enumerate([t, *ramp, d["life"], d["sd"]], 1):
            ip.cell(i, j, v).font = BLUE if j > 1 else Font()
        trow[t] = i
    _head(ip, 21, ["Segment", "EBITDA margin FY2026"])
    srow = {}
    for i, (s, m) in enumerate([*c.ebitda_margin.items(), ("Corporate", 0.0)], 22):
        ip.cell(i, 1, s)
        ip.cell(i, 2, float(m)).font = BLUE
        srow[s] = i
    p0 = 31
    _head(ip, p0 - 1, ["Id", "Project", "Segment", "Type", "Investment, $m", "Spent in start year", "Spent in next year", "Sales per $ of capex",
                       "Savings per $ of capex", "Launch cost per $ of capex", "Probability of success", "Mandatory", "Exclusive group", "Requires"])
    prow = {}
    for i, p in enumerate(projects, p0):
        ph = list(p.phase) + [0.0] * (2 - len(p.phase))
        for j, v in enumerate([p.id, p.name, p.segment, p.type, p.capex, *ph, p.sales_per_capex, p.savings_rate, p.launch_rate, p.probability,
                               "yes" if p.mandatory else "", p.exclusive, p.requires], 1):
            ip.cell(i, j, v).font = BLUE if 5 <= j <= 11 else Font()
        prow[p.id] = i
    for col, wd in zip("ABCDEFGHIJKLMN", (52, 32, 30, 12, 12, 11, 11, 11, 11, 12, 12, 11, 12, 10)):
        ip.column_dimensions[col].width = wd

    cf = wb.create_sheet("Cash flows")
    cf["A1"], cf["A1"].font = "Yearly cash flows, $m. Year 0 is the year spending starts.", BOLD
    first = {}
    W = "WACC!$B$17"
    for k, p in enumerate(projects):
        r0 = 3 + k * BLOCK
        first[p.id] = r0 + 1
        i, t, sm = prow[p.id], trow[p.type], srow[p.segment]
        IP = lambda col: f"Inputs!${col}${i}"
        life, margin = f"Inputs!$E${t}", f"Inputs!$B${sm}"
        _head(cf, r0, [f"{p.id} {p.name}"] + list(range(N + 1)))
        R = {n: r0 + 1 + j for j, n in enumerate(ROWS)}
        for n in ROWS:
            cf.cell(R[n], 1, n)
        bolt = p.type == "bolt-on"
        for y in range(N + 1):
            col, prev = L(2 + y), L(1 + y)
            Y = f"{col}${r0}"
            ref = lambda n, c_=col: f"{c_}{R[n]}"
            if bolt:
                sales = 0 if y == 0 else (f"=IF({Y}>{life},0,{'(' + IP('E') + '/' + MULT + ')' if y == 1 else ref('Sales', prev)}"
                                          f"*(1+{BG}+MAX(0,{Y}-{BF})/({life}-{BF})*({BT}-{BG})))")
                ebitda = f"={ref('Sales')}*{margin}"
                capex = f"={IP('E')}" if y == 0 else f"={BR}*{ref('Sales')}"
                dep = 0 if y == 0 else f"={ref('Capital spending')}"
                base = f"{NWC}*{IP('E')}/{MULT}" if y == 1 else f"{NWC}*{ref('Sales', prev)}"
                nwc = 0 if y == 0 else f"=IF({Y}>{life},0,{NWC}*{ref('Sales')}-{base})"
                tv = f"=IF({Y}={life},({ref('NOPAT')}*(1+{BT})-{NWC}*{ref('Sales')}*{BT})/({W}-{BT}),0)"
            else:
                scale = f"INDEX(Inputs!$B${t}:$D${t},MIN({Y},3))*(1+{G})^({Y}-1)*{IP('K')}*{IP('E')}"
                sales = 0 if y == 0 else f"=IF({Y}>{life},0,{scale}*{IP('H')})"
                sav = f"IF({Y}>{life},0,{scale}*{IP('I')})"
                ebitda = 0 if y == 0 else f"={ref('Sales')}*{margin}+{sav}" + (f"-{IP('E')}*{IP('J')}" if y == 1 else "")
                capex = f"={IP('E')}*{IP('F')}" if y == 0 else f"={IP('E')}*{IP('G')}" if y == 1 else 0
                dep = 0 if y == 0 else f"=IF({Y}>{life},0,{IP('E')}*{IP('F')}/{life}" + (f"+{IP('E')}*{IP('G')}/({life}-1))" if y > 1 else ")")
                held = lambda c_, h: f"IF({h}>={life},0,{NWC}*{c_}{R['Sales']})"
                nwc = 0 if y == 0 else f"={held(col, Y)}-{held(prev, prev + '$' + str(r0))}"
                tv = 0
            cells = {"Sales": sales, "EBITDA": ebitda, "Depreciation": dep, "NOPAT": f"=({ref('EBITDA')}-{ref('Depreciation')})*(1-{TAX})",
                     "Capital spending": capex, "Working capital": nwc,
                     "Free cash flow": f"={ref('NOPAT')}+{ref('Depreciation')}-{ref('Capital spending')}-{ref('Working capital')}",
                     "Terminal value": tv, "Total cash flow": f"={ref('Free cash flow')}+{ref('Terminal value')}",
                     "Invested capital": f"={ref('Invested capital', prev) + '+' if y else ''}{ref('Capital spending')}-{ref('Depreciation')}+{ref('Working capital')}",
                     "EVA": f"={ref('NOPAT')}" + (f"-IF({Y}>{life},0,{W}*{ref('Invested capital', prev)})" if y else "")}
            for n, v in cells.items():
                cf.cell(R[n], 2 + y, v).number_format = "#,##0.0;(#,##0.0);-"
        for n in ("Total cash flow", "EVA"):
            cf.cell(R[n], 1).font = BOLD
    cf.column_dimensions["A"].width = 34
    cf.freeze_panes = "B2"

    sm = wb.create_sheet("Summary", 0)
    sm["A1"], sm["A1"].font = "Capital projects: value and selection", Font(bold=True, size=14)
    sm["A2"], sm["A2"].font = WARNING, Font(bold=True, color="C00000")
    s0 = 5
    _head(sm, s0 - 1, ["Id", "Project", "Segment", "Type", "Investment, $m", "NPV, $m", "IRR", "Profitability index", "ROIC, year 5", "EVA, year 5, $m",
                       "PV of EVA, $m", "Start year (0 = not funded)", "NPV at FY2027, $m"])
    srow_ = {}
    a, z, z1 = "B", L(2 + N), "C"
    for i, p in enumerate(projects, s0):
        f0 = first[p.id]
        rr = {n: f0 + j for j, n in enumerate(ROWS)}
        rng = lambda n, c_=z1: f"'Cash flows'!${c_}${rr[n]}:${z}${rr[n]}"
        one = lambda n, c_: f"'Cash flows'!${c_}${rr[n]}"
        vals = [p.id, p.name, p.segment, p.type, f"=Inputs!$E${prow[p.id]}",
                f"={one('Total cash flow', 'B')}+NPV({W},{rng('Total cash flow')})", f"=IRR({rng('Total cash flow', 'B')},0.1)",
                f"=1+F{i}/(E{i}*(Inputs!$F${prow[p.id]}+Inputs!$G${prow[p.id]}/(1+{W})))",
                f"={one('NOPAT', 'G')}/{one('Invested capital', 'F')}", f"={one('EVA', 'G')}",
                f"={one('EVA', 'B')}+NPV({W},{rng('EVA')})", starts.get(p.id, 0), f"=IF(L{i}=0,0,F{i}/(1+{W})^(L{i}-{START_YEARS[0]}))"]
        for j, (v, fmt) in enumerate(zip(vals, ["@"] * 4 + ["#,##0", "#,##0.0", "0.0%", "0.00", "0.0%", "#,##0.0", "#,##0.0", "0", "#,##0.0"]), 1):
            x = sm.cell(i, j, v)
            x.number_format = fmt
            if j == 12:
                x.font = BLUE
        srow_[p.id] = i
    e0 = s0 + len(projects) - 1
    sm.cell(e0 + 1, 2, "Portfolio").font = BOLD
    for col, f in (("E", f"=SUMIF(L{s0}:L{e0},\">0\",E{s0}:E{e0})"), ("M", f"=SUM(M{s0}:M{e0})")):
        sm[f"{col}{e0 + 1}"], sm[f"{col}{e0 + 1}"].font, sm[f"{col}{e0 + 1}"].number_format = f, BOLD, "#,##0"
    for col, wd in zip("ABCDEFGHIJKLM", (6, 31, 29, 12, 12, 10, 9, 12, 9, 10, 10, 13, 12)):
        sm.column_dimensions[col].width = wd
    sm.freeze_panes = f"C{s0}"

    bd = wb.create_sheet("Budget", 1)
    bd["A1"], bd["A1"].font = "Limits for the selected portfolio, $m", Font(bold=True, size=14)
    _head(bd, 3, ["", *SPEND_YEARS])
    labels = ["Uncommitted pool at the top of the guidance band", "Uncommitted capex already in the plan", "Debt headroom in the plan at the leverage ceiling",
              "Capex of selected projects", "Bolt-on acquisitions", "Capex pool left", "Cumulative extra spending", "Debt headroom left", "Check"]
    for j, lab in enumerate(labels, 4):
        bd.cell(j, 1, lab)
    st, cap_, ty = f"Summary!$L${s0}:$L${e0}", f"Summary!$E${s0}:$E${e0}", f"Summary!$D${s0}:$D${e0}"
    pe = p0 + len(projects) - 1
    f1, f2 = f"Inputs!$F${p0}:$F${pe}", f"Inputs!$G${p0}:$G${pe}"
    for k, y in enumerate(SPEND_YEARS):
        q, pv = L(2 + k), L(1 + k)
        for j, v in ((4, b.pool_cap[y]), (5, b.pool_plan[y]), (6, b.debt_room[y])):
            bd[f"{q}{j}"], bd[f"{q}{j}"].font = float(v), BLUE
        spend = lambda op: f"=SUMPRODUCT(({ty}{op}\"bolt-on\")*{cap_}*(({st}={q}$3)*{f1}+({st}={q}$3-1)*{f2}))"
        bd[f"{q}7"], bd[f"{q}8"] = spend("<>"), spend("=")
        bd[f"{q}9"] = f"={q}4-{q}7"
        bd[f"{q}10"] = f"={pv + '10+' if k else ''}{q}7+{q}8-{q}5"
        bd[f"{q}11"] = f"={q}6-{q}10"
        bd[f"{q}12"] = f'=IF(AND({q}9>=-0.001,{q}11>=-0.001),"ok","over the limit")'
        for j in range(4, 12):
            bd[f"{q}{j}"].number_format = "#,##0;(#,##0);-"
    bd["A14"] = f"Leverage ceiling: {LEVERAGE_CEILING}x net debt / EBITDA (policy assumption). Project returns are not counted in the headroom."
    bd["A15"] = "The sheet checks money only. Exclusive groups, prerequisites, mandatory dates and segment minimums are enforced by the optimiser."
    bd.column_dimensions["A"].width = 58
    for ws_ in wb:
        ws_.page_setup.orientation = "landscape"
        ws_.sheet_properties.pageSetUpPr.fitToPage = True
        ws_.page_setup.fitToWidth, ws_.page_setup.fitToHeight = 1, 0
    path = Path(path)
    wb.save(path)
    return path
