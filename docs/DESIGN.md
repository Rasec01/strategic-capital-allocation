# Strategic Capital Allocation: design note (v2, corporate FP&A)

**Repo:** `Rasec01/strategic-capital-allocation`
**Case company:** The Procter & Gamble Company (NYSE: PG). Fiscal years end 30 June. Every figure comes from SEC filings and P&G's earnings releases.

## The question

How should P&G allocate its capital spending across its five segments and a set of growth and productivity projects? The allocation has to hit its targets for sales growth, core EPS and free-cash-flow productivity, and stay within its liquidity and rating constraints.

## Why P&G

| Need | What P&G discloses |
|---|---|
| Price-volume-mix bridges | Net-sales drivers for each segment every quarter: volume, foreign exchange, price, mix, other, plus organic sales |
| Budget vs actual on real numbers | Annual guidance issued in July and revised each quarter: all-in sales growth, organic sales growth, core EPS growth, capital spending as % of sales, free-cash-flow productivity, cash returned to shareholders. The actuals follow 12 months later |
| Capital allocation by segment | Capital expenditure, depreciation and amortisation, and pre-tax earnings for each segment (segment note in the 10-K) |
| Clean data source | XBRL tagging on SEC EDGAR, so every value can be checked automatically, as in the valuation project |

**Known gap:** P&G does not disclose assets by segment, because its chief decision-maker does not use them. ROIC and EVA by segment therefore rest on an **explicit allocation rule**: invested capital split pro rata to each segment's capital expenditure and depreciation. The rule is documented, and a sensitivity test shows how much the results depend on it. At group level, ROIC and EVA come straight from reported figures.

## What is real and what is assumed

- **Real (cited to filing and line):** everything historical; the guidance; the actuals; segment financials.
- **Assumed and labelled as such:** the set of candidate investments; their cash-flow profiles; the correlations between scenarios.
  - Each project is sized from P&G's own disclosures (capital spending as % of sales, productivity targets, segment margins) and listed in an assumptions register with its source.
  - The memo never presents a candidate project as one P&G has actually announced.

## Modules

| # | Module | Output |
|---|---|---|
| 1 | Data layer | Segment and group panel FY2016–FY2026 from XBRL, plus quarterly sales drivers, guidance and actuals. Every value cited; reconciled to the 10-K totals |
| 2 | Enterprise planning | Driver-based FY2027–FY2031 plan: volume, price, mix, FX → sales → margins → earnings, cash flow and balance sheet, by segment. Built in Excel with live formulas and mirrored in Python |
| 3 | Performance management | Budget vs actual for FY2024–FY2026 against P&G's own guidance; price-volume-mix bridges and margin bridges by segment |
| 4 | Investment evaluation | NPV, IRR, payback, profitability index, ROIC and EVA for each candidate project, using a WACC built as in the valuation project |
| 5 | Optimisation | Mixed-integer selection with SciPy `milp` (HiGHS). Constraints: capex at 4–5% of sales (P&G's own guidance band), dividend and buyback commitments, net-debt/EBITDA ceiling, minimum liquidity, strategic minimums by segment. Efficient frontier of NPV against downside risk |
| 6 | Risk | Monte Carlo on volume, price, commodity costs and FX, with correlations estimated from P&G's own quarterly sales-driver history; CVaR of free cash flow; stress cases |
| 7 | Treasury | Liquidity runway, financing mix, covenant-style headroom tests, and the effect on the credit rating |
| 8 | Governance | Signals that would change the advice, solved from the model. An investment-committee decision log and post-investment tracking were planned but not built, because the projects are hypothetical |

## Deliverables

1. Python engine with tests and CI.
2. Excel model built from live formulas.
3. **Power BI report** as a Power BI Project (`.pbip`). Its data model, DAX measures and report layout are plain text in the repo, so they can be reviewed in git, and the project opens directly in Power BI Desktop. The data sits inside the model files.
4. Interactive executive dashboard (a web page).
5. Board-level investment presentation (Slides artifact, exportable to PowerPoint).
6. Validation: XBRL reconciliation, Python against Excel, solver checks and Python against Power BI, all as automated tests or the Model checks page of the report.

## Build plan

1. **Data layer and reconciliation.** You download the EDGAR files and run one check on your machine.
2. **Driver-based plan and Excel model.**
3. **Budget vs actual and bridges.**
4. **Investment evaluation and optimisation.**
5. **Risk and treasury.**
6. **Power BI.** You open the `.pbip` in Power BI Desktop and publish or screenshot it.
7. **Board deck, dashboard, README and website card.**
