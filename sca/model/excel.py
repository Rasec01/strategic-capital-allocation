"""Excel version of the plan: every projected number is a live formula.

Sheets: Assumptions (inputs, blue), Plan (formulas, black), Checks (FY2027
plan against P&G's guidance), Sources. Python (plan.py) and the workbook use
the same equations; tests recalculate the file in LibreOffice and compare.
"""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .plan import BASE, SEGMENTS, YEARS, Assumptions

BLUE = Font(color="1F4E9E")
BOLD = Font(bold=True)
HEAD = PatternFill("solid", fgColor="0B1F3A")
HEAD_FONT = Font(bold=True, color="FFFFFF")
COLS = {BASE: "C", **{fy: get_column_letter(4 + i) for i, fy in enumerate(YEARS)}}


class Sheet:
    def __init__(self, ws):
        self.ws, self.row, self.cells = ws, 1, {}

    def header(self, title: str):
        self.ws.cell(self.row, 2, title).font = HEAD_FONT
        for c in range(2, 4 + len(YEARS)):
            self.ws.cell(self.row, c).fill = HEAD
        for fy, col in COLS.items():
            cell = self.ws[f"{col}{self.row}"]
            cell.value, cell.font = f"FY{fy}", HEAD_FONT
        self.row += 1

    def line(self, key: tuple, label: str, values: dict, fmt: str = "#,##0", input_=False, bold=False):
        self.ws.cell(self.row, 2, label).font = BOLD if bold else Font()
        for fy, v in values.items():
            cell = self.ws[f"{COLS[fy]}{self.row}"]
            cell.value, cell.number_format = v, fmt
            if input_:
                cell.font = BLUE
            elif bold:
                cell.font = BOLD
        self.cells[key] = self.row
        self.row += 1

    def blank(self, n=1):
        self.row += n

    def ref(self, key: tuple, fy: int, sheet: str | None = None) -> str:
        r = f"{COLS[fy]}{self.cells[key]}"
        return f"'{sheet}'!{r}" if sheet else r


def write_workbook(a: Assumptions, path: Path) -> Path:
    wb = Workbook()
    A = Sheet(wb.active)
    A.ws.title = "Assumptions"
    P = Sheet(wb.create_sheet("Plan"))
    for ws in (A.ws, P.ws):
        ws.page_setup.orientation = "landscape"
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.column_dimensions["B"].width = 42
        for col in COLS.values():
            ws.column_dimensions[col].width = 13
        ws.freeze_panes = "C2"

    pct, x = "0.00", "0.0%"
    yrs = lambda vals: dict(zip(YEARS, vals))

    # ------------------------------------------------------------------ assumptions
    A.header("Segment drivers (percentage points)")
    for s in SEGMENTS:
        A.ws.cell(A.row, 2, s).font = BOLD
        A.row += 1
        for item, src in (("volume", a.volume), ("price", a.price), ("mix", a.mix), ("fx", a.fx), ("acquisitions", a.acquisitions)):
            A.line((s, item), f"  {item.capitalize()} (pp)", yrs(src[s]), pct, input_=True)
        A.line((s, "ebt_margin"), "  Pre-tax margin", yrs(a.ebt_margin[s]), x, input_=True)
        A.line((s, "da_ratio"), "  D&A / sales", {BASE: a.da_ratio[s]}, x, input_=True)
        A.line((s, "capex_share"), "  Share of group capex", {BASE: a.capex_share[s]}, x, input_=True)
        A.line((s, "base_sales"), "  FY2026 net sales ($m, actual)", {BASE: a.base_sales[s]}, input_=True)
    A.blank()
    A.header("Group inputs")
    A.line(("g", "capex_pct"), "Capital spending (% of sales)", yrs(a.capex_pct_sales), pct, input_=True)
    A.line(("g", "corp_sales"), "Corporate net sales ($m)", {BASE: a.base_corporate_sales, **yrs(a.corporate_sales)}, input_=True)
    A.line(("g", "corp_ebt"), "Corporate pre-tax ($m)", yrs(a.corporate_ebt), input_=True)
    A.line(("g", "corp_da"), "Corporate D&A ($m)", yrs(a.corporate_da), input_=True)
    A.line(("g", "net_int"), "Net interest inside pre-tax earnings ($m)", yrs(a.net_interest), input_=True)
    A.line(("g", "buybacks"), "Share repurchases ($m)", yrs(a.buybacks), input_=True)
    A.line(("g", "acq_cash"), "Acquisitions, cash ($m)", yrs(a.acquisition_cash), input_=True)
    A.line(("g", "price"), "Share price for buybacks ($)", yrs(a.share_price), "0.00", input_=True)
    A.line(("g", "tax"), "Tax rate", {BASE: a.tax_rate}, x, input_=True)
    A.line(("g", "nci"), "Non-controlling interest share of net earnings", {BASE: a.nci_share}, "0.00%", input_=True)
    A.line(("g", "nwc"), "Net working capital (% of sales)", {BASE: a.nwc_pct_sales}, pct, input_=True)
    A.line(("g", "div_growth"), "Dividend per share growth (%)", {BASE: a.dividend_growth}, pct, input_=True)
    A.line(("g", "base_nd"), "FY2026 net debt ($m, actual)", {BASE: a.base_net_debt}, input_=True)
    A.line(("g", "base_div"), "FY2026 dividends paid ($m, actual)", {BASE: a.base_dividends}, input_=True)
    A.line(("g", "base_shares"), "FY2026 diluted shares (m, actual)", {BASE: a.base_shares}, "#,##0.0", input_=True)
    A.line(("g", "base_ni"), "FY2026 net earnings attributable ($m, actual)", {BASE: a.base_net_income}, input_=True)
    A.line(("g", "base_eps"), "FY2026 diluted EPS ($, actual)", {BASE: a.base_eps}, "0.00", input_=True)

    ar = lambda k, fy: A.ref(k, fy, "Assumptions")
    base = lambda k: A.ref(k, BASE, "Assumptions").replace("!C", "!$C$")

    # ------------------------------------------------------------------ plan: segments
    P.header("Segments ($m)")
    for s in SEGMENTS:
        P.ws.cell(P.row, 2, s).font = BOLD
        P.row += 1
        P.line((s, "organic"), "  Organic growth (pp)", {fy: f"={ar((s,'volume'),fy)}+{ar((s,'price'),fy)}+{ar((s,'mix'),fy)}" for fy in YEARS}, pct)
        P.line((s, "growth"), "  Net sales growth (pp)", {fy: f"={P.ref((s,'organic'),fy)}+{ar((s,'fx'),fy)}+{ar((s,'acquisitions'),fy)}" for fy in YEARS}, pct)
        sales = {BASE: f"={base((s,'base_sales'))}"}
        prev = BASE
        for fy in YEARS:
            sales[fy] = f"={COLS[prev]}{{r}}*(1+{P.ref((s,'growth'),fy)}/100)"
            prev = fy
        r = P.row
        P.line((s, "sales"), "  Net sales", {k: v.replace("{r}", str(r)) for k, v in sales.items()}, bold=True)
        P.line((s, "ebt"), "  Pre-tax earnings", {fy: f"={P.ref((s,'sales'),fy)}*{ar((s,'ebt_margin'),fy)}" for fy in YEARS})
        P.line((s, "da"), "  D&A", {fy: f"={P.ref((s,'sales'),fy)}*{base((s,'da_ratio'))}" for fy in YEARS})
        P.line((s, "capex"), "  Capital spending", {fy: f"=Plan!{COLS[fy]}{{cap}}*{base((s,'capex_share'))}" for fy in YEARS})
    P.blank()

    # ------------------------------------------------------------------ plan: group
    P.header("Group ($m)")
    seg_sum = lambda item, fy: "+".join(P.ref((s, item), fy) for s in SEGMENTS)
    P.line(("G", "sales"), "Net sales", {fy: f"={seg_sum('sales', fy)}+{ar(('g','corp_sales'),fy)}" for fy in [BASE] + YEARS}, bold=True)
    P.line(("G", "growth"), "Net sales growth (%)", {fy: f"=({P.ref(('G','sales'),fy)}/{P.ref(('G','sales'),fy-1)}-1)*100" for fy in YEARS}, pct)
    P.line(("G", "ebt"), "Pre-tax earnings", {fy: f"={seg_sum('ebt', fy)}+{ar(('g','corp_ebt'),fy)}" for fy in YEARS}, bold=True)
    P.line(("G", "tax"), "Income taxes", {fy: f"={P.ref(('G','ebt'),fy)}*{base(('g','tax'))}" for fy in YEARS})
    P.line(("G", "ni"), "Net earnings", {fy: f"={P.ref(('G','ebt'),fy)}-{P.ref(('G','tax'),fy)}" for fy in YEARS})
    P.line(("G", "ni_attrib"), "Net earnings attributable to P&G", {BASE: f"={base(('g','base_ni'))}", **{fy: f"={P.ref(('G','ni'),fy)}*(1-{base(('g','nci'))})" for fy in YEARS}}, bold=True)
    P.line(("G", "da"), "D&A", {fy: f"={seg_sum('da', fy)}+{ar(('g','corp_da'),fy)}" for fy in YEARS})
    P.line(("G", "ebitda"), "EBITDA (pre-tax + net interest + D&A)", {fy: f"={P.ref(('G','ebt'),fy)}+{ar(('g','net_int'),fy)}+{P.ref(('G','da'),fy)}" for fy in YEARS})
    cap_row = P.row
    P.line(("G", "capex"), "Capital spending", {fy: f"={ar(('g','capex_pct'),fy)}/100*{P.ref(('G','sales'),fy)}" for fy in YEARS})
    P.line(("G", "capex_pct"), "Capital spending (% of sales)", {fy: f"={P.ref(('G','capex'),fy)}/{P.ref(('G','sales'),fy)}*100" for fy in YEARS}, pct)
    P.line(("G", "dnwc"), "Change in net working capital", {fy: f"={base(('g','nwc'))}/100*({P.ref(('G','sales'),fy)}-{P.ref(('G','sales'),fy-1)})" for fy in YEARS})
    P.line(("G", "cfo"), "Operating cash flow", {fy: f"={P.ref(('G','ni'),fy)}+{P.ref(('G','da'),fy)}-{P.ref(('G','dnwc'),fy)}" for fy in YEARS})
    P.line(("G", "fcf"), "Free cash flow", {fy: f"={P.ref(('G','cfo'),fy)}-{P.ref(('G','capex'),fy)}" for fy in YEARS}, bold=True)
    P.line(("G", "fcf_prod"), "Free cash flow productivity (%)", {fy: f"={P.ref(('G','fcf'),fy)}/{P.ref(('G','ni_attrib'),fy)}*100" for fy in YEARS}, pct)
    r = P.row
    P.line(("G", "shares"), "Diluted shares (m, year end)", {BASE: f"={base(('g','base_shares'))}", **{fy: f"={COLS[fy-1]}{r}-{ar(('g','buybacks'),fy)}/{ar(('g','price'),fy)}" for fy in YEARS}}, "#,##0.0")
    dps = {fy: f"={base(('g','base_div'))}*(1+{base(('g','div_growth'))}/100)^{i + 1}*{P.ref(('G','shares'),fy)}/{base(('g','base_shares'))}" for i, fy in enumerate(YEARS)}
    P.line(("G", "div"), "Dividends", dps)
    P.line(("G", "buyback"), "Share repurchases", {fy: f"={ar(('g','buybacks'),fy)}" for fy in YEARS})
    P.line(("G", "acq"), "Acquisitions", {fy: f"={ar(('g','acq_cash'),fy)}" for fy in YEARS})
    r = P.row
    P.line(("G", "nd"), "Net debt", {BASE: f"={base(('g','base_nd'))}", **{fy: f"={COLS[fy-1]}{r}+{P.ref(('G','div'),fy)}+{P.ref(('G','buyback'),fy)}+{P.ref(('G','acq'),fy)}-{P.ref(('G','fcf'),fy)}" for fy in YEARS}}, bold=True)
    P.line(("G", "lev"), "Net debt / EBITDA (x)", {fy: f"={P.ref(('G','nd'),fy)}/{P.ref(('G','ebitda'),fy)}" for fy in YEARS}, "0.00")
    P.line(("G", "eps"), "Diluted EPS ($, average shares)", {BASE: f"={base(('g','base_eps'))}", **{fy: f"={P.ref(('G','ni_attrib'),fy)}/(({P.ref(('G','shares'),fy-1)}+{P.ref(('G','shares'),fy)})/2)" for fy in YEARS}}, "0.00", bold=True)
    P.line(("G", "eps_growth"), "Diluted EPS growth (%)", {fy: f"=({P.ref(('G','eps'),fy)}/{P.ref(('G','eps'),fy-1)}-1)*100" for fy in YEARS}, pct)

    # resolve the forward reference to the group capex row
    for row in P.ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and "{cap}" in c.value:
                c.value = c.value.replace("{cap}", str(cap_row))

    # ------------------------------------------------------------------ checks against guidance
    C = wb.create_sheet("Checks")
    C.column_dimensions["B"].width = 40
    for col in "CDEFG":
        C.column_dimensions[col].width = 14
    heads = ["Measure", "Plan FY2027", "Guidance low", "Guidance high", "Result", "Guidance source"]
    for j, h in enumerate(heads):
        cell = C.cell(1, 2 + j, h)
        cell.font, cell.fill = HEAD_FONT, HEAD
    g = lambda k: P.ref(("G", k), 2027, "Plan")
    org_w = "+".join(f"{P.ref((s,'organic'),2027,'Plan')}*{P.ref((s,'sales'),BASE,'Plan')}" for s in SEGMENTS)
    checks = [
        ("Organic sales growth (%)", f"=({org_w})/({'+'.join(P.ref((s,'sales'),BASE,'Plan') for s in SEGMENTS)})", 1, 3, "July 2026 release; maintained October 2026"),
        ("All-in sales growth (%)", f"={g('growth')}", 2, 4, "October 2026 release (incl. Thorne)"),
        ("Diluted EPS growth (%)", f"={g('eps_growth')}", 1, 5, "July 2026 release, vs FY2026 $6.62"),
        ("Capital spending (% of sales)", f"={g('capex_pct')}", 4.5, 5.5, "July 2026 release"),
        ("Free cash flow productivity (%)", f"={g('fcf_prod')}", 85, 90, "July 2026 release (adjusted)"),
    ]
    for i, (label, f, lo, hi, src) in enumerate(checks, start=2):
        C.cell(i, 2, label)
        C.cell(i, 3, f).number_format = "0.00"
        C.cell(i, 4, lo)
        C.cell(i, 5, hi)
        C.cell(i, 6, f'=IF(C{i}<D{i},"below",IF(C{i}>E{i},"above","within"))')
        C.cell(i, 7, src)

    S = wb.create_sheet("Sources")
    S.column_dimensions["B"].width = 22
    S.column_dimensions["C"].width = 140
    S.cell(1, 2, "Input").font = BOLD
    S.cell(1, 3, "Source").font = BOLD
    for i, (k, v) in enumerate(a.sources.items(), start=2):
        S.cell(i, 2, k)
        S.cell(i, 3, v).alignment = Alignment(wrap_text=True)
    S.cell(len(a.sources) + 3, 2, "Blue cells on Assumptions are inputs; every other number is a formula.").font = Font(italic=True)

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
