# Strategic Capital Allocation: P&G

FP&A and capital-allocation platform built on **The Procter & Gamble Company**, using only its SEC filings. It covers:
- a driver-based plan;
- budget vs actual against P&G's own guidance;
- price-volume-mix bridges;
- investment evaluation;
- capital allocation through mixed-integer optimisation;
- risk and treasury constraints;
- investment governance.

Outputs are an Excel model, a Power BI report and a board presentation.

> **Status: step 4 of 7, investment evaluation and optimisation.** The data layer, the driver-based plan and performance management (steps 1–3) are complete. Every historical figure is cited to its filing. See [docs/DESIGN.md](docs/DESIGN.md) for the full plan.

## Quick start

```bash
pip install -r requirements.txt
export SEC_USER_AGENT="Your Name you@example.com"   # SEC fair-access policy
python -m sca download   # ~70 MB from SEC EDGAR into data/raw/
python -m sca build      # parsed panels in data/processed/ + run manifest in runs/
python -m sca show       # budget vs actual
python -m sca plan       # FY2027–FY2031 base case + Excel model (data/processed/plan_base.xlsx)
python -m sca perform    # budget vs actual in $, bridges, FY2027 tracking (data/processed/perf_*.csv)
python -m sca allocate   # project evaluation + optimal portfolio + workbook (data/processed/capital_projects.xlsx)
python -m pytest -q
```

## Data layer

| Panel | Source | Coverage | Check |
|---|---|---|---|
| Group financials (34 items) | XBRL companyfacts | FY2015–FY2026, as first reported | Pre-tax income − tax + discontinued operations = net income, every year |
| Segment results (revenue, cost of products sold, SG&A, pre-tax and net earnings, depreciation and amortisation, capex, assets) | 10-K XBRL instances, dimensional facts | FY2012–FY2026, five segments + Corporate | Segments + Corporate = consolidated, to within $1m, FY2016–FY2026 |
| Net-sales drivers (volume, FX, price, mix, other, organic) | 8-K earnings releases | Every quarter, FY2015 to FY2027 Q1 | Components add up to net sales growth, to within rounding |
| Guidance (initial and final) | 8-K earnings releases | FY2017–FY2027 | Every quote verified verbatim against its source |
| Fiscal-year actuals | Fourth-quarter releases + XBRL | FY2016–FY2026 | Matches the release headline |

Notes on the data:
- P&G renamed its XBRL segment members between filings, and changed segment tagging under ASU 2023-07 in FY2025. The parser handles both forms.
- Guidance is stated in prose. The parser turns it into numeric ranges and keeps the quote. Where it reads a sentence wrongly, the corrected value is recorded in [`data/reference/guidance_register.csv`](data/reference/guidance_register.csv) together with the reason.

## First finding: how P&G's results compared with its July guidance

Each year's actual result compared with the range P&G gave in July, before the fiscal year started (FY2017–FY2026):

| Metric | Above range | Within | Below |
|---|---|---|---|
| Organic sales growth | 5 | 3 | 2 |
| Core EPS growth | 4 | 3 | 1 |
| Adjusted free-cash-flow productivity | 7 | 0 | 1 |
| Capital spending, % of sales | 1 | 1 | 5 |

Capital spending came in **below** the guided band every year from FY2020 to FY2024. It then went **above** it in FY2026, at 5.07% of sales against 4–5%. That pattern is the starting point for the capital-allocation module.

## Driver-based plan, FY2027–FY2031

Each segment's net sales grow by **volume + price + mix + FX + acquisitions**. Pre-tax earnings, D&A and capital spending follow from them, and the group adds up the segments and Corporate. From there the plan works through to:
- net earnings;
- operating and free cash flow;
- dividends, buybacks and acquisitions;
- net debt;
- diluted EPS.

The Excel model ([`sca/model/excel.py`](sca/model/excel.py)) writes the same equations as live formulas:
- blue cells are inputs; every other number is a formula;
- a *Checks* sheet compares FY2027 with P&G's guidance;
- a *Sources* sheet documents every input.

The tests recalculate the workbook in LibreOffice and require it to match the Python projection to within 1e-9.

**How the base case is calibrated:**

| Input | Basis |
|---|---|
| Volume / price / mix by segment | Each segment's FY2017–FY2026 average mix of drivers. Scaled so group organic growth is 2.0% in FY2027 (midpoint of P&G's 1–3% guidance), rising to 3.0% from FY2029 (assumption) |
| Thorne acquisition | The October 2026 guidance raised all-in growth by one point (to 2–4%). That uplift goes to Health Care. The cash outflow is $3.9bn, from Note 8 of the 10-Q |
| Margins, D&A, capex split by segment | FY2026 segment actuals, held flat (assumption) |
| Capital spending | 5.0% of sales in FY2027 (midpoint of the 4.5–5.5% guidance), then 4.5% (assumption) |
| Payouts | Buybacks of $5bn a year (FY2027 guidance) at $173.94 a share, the close of 22 December 2026; dividends per share growing 5% (assumption) |

**FY2027 base case against P&G's guidance:**

| Measure | Plan | Guidance | Result |
|---|---|---|---|
| Organic sales growth | 2.0% | 1–3% | within |
| All-in sales growth | 3.0% | 2–4% | within |
| Diluted EPS growth | 2.8% | 1–5% | within |
| Capital spending | 5.0% of sales | 4.5–5.5% | within |
| Free cash flow productivity | 93% | 85–90% | above |

The plan's free-cash-flow productivity comes out above guidance. The model doesn't capture the extra cash items behind P&G's adjusted measure (restructuring cash, timing of tax payments). That gap is one of the points to stress in the risk step.

## Performance management

### Budget vs actual, in dollars

The budget is the midpoint of the guidance P&G gave in July, before each year started.

| | FY2024 | FY2025 | FY2026 |
|---|---|---|---|
| Net sales, budget ($m) | 84,876 | 86,560 | 86,813 |
| Net sales, actual ($m) | 84,039 | 84,284 | 87,032 |
| **Sales variance ($m)** | **−837** | **−2,276** | **+219** |
| of which organic growth | −410 | −1,681 | −843 |
| of which currency, portfolio and rounding | −427 | −595 | +1,062 |
| Core EPS, budget / actual ($) | n/a / 6.59 | 6.99 / 6.83 | 6.97 / 6.89 |
| Capital spending, budget / actual ($m) | 4,244 / 3,322 | 3,895 / 3,773 | 3,907 / 4,409 |

FY2026 sales beat the budget, but only because of currency: organic growth fell about $0.8bn short. Core EPS has no FY2024 budget because the July 2023 release guided diluted EPS only. The organic split uses P&G's whole-percent growth rates, so it is accurate to about ±$0.4bn.

### Price-volume-mix bridge

![FY2026 net sales bridge](docs/figures/sales_bridge_fy2026.svg)

Each quarter's reported driver percentages are applied to that segment's sales in the same quarter a year earlier. P&G rounds the percentages, so the part they don't explain has its own bar; it is at most $66m for any segment in FY2024–FY2026. The quarterly segment sales, read from the earnings releases, add up to the 10-K figures to within $1m for every segment and year from FY2018 to FY2026.

### Gross-margin bridge

![Gross margin bridge](docs/figures/gross_margin_bridge_fy2023_fy2026.svg)

P&G explains its gross margin in prose every quarter. [`gross_margin.py`](sca/performance/gross_margin.py) records each component as a verbatim quote. For all 17 quarters from FY2023 Q1 to FY2027 Q1, the components add up exactly to the change P&G states. The sales-weighted average of the four quarters matches the change in the 10-K gross margin to within 8 basis points every year.

- Productivity savings added about 560 basis points over three years, and pricing about 250.
- Unfavourable product mix cost about 310, and product reinvestment about 160.
- The mix problem sits **inside** segments. Sales moving between segments changed the group's pre-tax margin by less than 2 basis points a year in FY2024–FY2026.

### FY2027 tracking after the first quarter

| Segment | Plan growth, full year | Q1 growth | Growth needed in Q2–Q4 | Pre-tax margin needed in Q2–Q4 | Same quarters last year |
|---|---|---|---|---|---|
| Beauty | 2.1% | 6.4% | 0.6% | 20.2% | 19.7% |
| Grooming | 1.2% | 4.0% | 0.2% | 26.8% | 27.1% |
| Health Care | 9.9% | 3.0% | 12.3% (2.9% without Thorne) | 23.6% | 24.1% |
| Fabric & Home Care + Corporate | 2.3% | 3.8% | 1.8% | 20.1% | 20.2% |
| Baby, Feminine & Family Care | 1.0% | 2.9% | 0.4% | 24.9% | 24.3% |
| **Group** | **3.0%** | **4.0%** | **2.6% (1.3% without Thorne)** | **22.3%** | **22.2%** |

Sales are ahead of plan. Margin is the risk: the first quarter earned 25.9% before tax against 27.0% a year earlier, and the plan needs the remaining quarters to stop that decline.

Fabric & Home Care and Corporate are shown together because P&G moved Habitat Care from one to the other in Q1 FY2027 and has restated only that quarter's comparative.

## Capital allocation

> **The 20 projects are hypothetical.** P&G does not publish project-level data. Each project's size is scaled from its segment's FY2026 capital spending, and its margin is the segment's FY2026 EBITDA margin. Sales per dollar invested, savings rates, ramp-up, project life and probability of success are assumptions, all listed in [`projects.py`](sca/capital/projects.py) and in blue in the workbook. The results show how the method works; they are not a view on P&G's real projects.

### Cost of capital: 8.32%

| Input | Value | Source |
|---|---|---|
| Risk-free rate | 5.02% | 10-year Treasury, 22 December 2026 |
| Equity risk premium | 4.62% | Damodaran, implied, 1 December 2026 |
| Unlevered beta | 0.74 (0.785 relevered) | Damodaran, Household Products, January 2026 |
| Credit spread | 0.70% | Damodaran, A1/A+; P&G is Aa3/AA− |
| Debt / equity | $34.1bn / $421bn | FY2026 10-K; market value at $173.94 a share |

The industry beta is used instead of P&G's own regression beta, which data sites put near 0.3 and which would give an implausibly low cost of equity.

### Evaluation

For every project: NPV, IRR, profitability index, payback, ROIC and EVA. Tests check that NPV equals the present value of EVA plus any value left above book capital. The price paid for the two bolt-on acquisitions uses Thorne's implied multiple, about 3.4 times sales.

### Optimisation

A mixed-integer programme ([`optimise.py`](sca/capital/optimise.py), solved with HiGHS) decides which projects to fund and in which year they start. It maximises NPV subject to:
- the uncommitted part of the capex pool, up to the top of P&G's guidance band;
- net debt of at most 1.25× EBITDA, without counting any return from the projects;
- one mandatory compliance project, two mutually exclusive diaper projects and one project that needs another first;
- at least one project in every segment.

| Portfolio | NPV ($m) | Average NPV in the worst 10% of scenarios ($m) | Projects |
|---|---|---|---|
| **Optimiser** | **2,444** | **1,333** | 17 |
| Ranked by NPV | 2,301 | 1,139 | 16 |
| Ranked by IRR or profitability index | 2,273 | 1,179 | 17 |

- **Ranking by IRR misses the pair that only pays together.** The data platform (P18) has one of the lowest IRRs, 14.7%, but it unlocks the network automation (P19), at 21.4%. A ranked list reaches the platform too late.
- **Scarce money favours the smaller diaper project.** The greenfield plant has the higher NPV ($373m against $249m), but debottlenecking earns more per dollar. With $100m a year more to spend, the optimiser switches to the plant.
- **Another $100m a year of capex is worth about $77m of NPV; $100m less costs about $132m.**
- **The selection is stable.** The same 17 projects are chosen with a WACC one point higher or lower. At two points higher, one bolt-on acquisition drops out.
- **There is almost no trade-off between value and downside in this set.** The most cautious portfolio gives up $27m of NPV to improve the worst-case average by only $8m, because the best projects are also the ones that diversify.

Scenario shocks use the volatility and correlation of P&G's own organic growth and segment margins over FY2018–FY2026. Step 5 extends this to the full plan.
