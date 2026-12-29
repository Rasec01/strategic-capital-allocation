# Strategic Capital Allocation: P&G

Can Procter & Gamble afford its plan, which projects should it fund, and how should it pay for them? This repo answers those questions with a five-year plan, a project optimiser and a risk model, built from P&G's SEC filings.

**[Open the interactive dashboard](https://cesarglez.com/capital.html)**

![Capital allocation page of the Power BI report](docs/figures/powerbi_capital.png)

## What it found

- **The plan pays for itself.** Free cash flow covers dividends and buybacks from FY2028, though with only $51m to spare that year once maturing debt is refinanced at today's rates. Net debt / EBITDA peaks at 1.16x.
- **Currency hid a weak year.** FY2026 sales beat the first budget by $219m, but organic growth fell $843m short of the midpoint of guidance.
- **An optimiser beats a ranking.** Under the same budget, it finds $171m more net present value than ranking projects by IRR ($2,444m against $2,273m).
- **How projects are paid for matters most.** Using new debt raises the chance of passing 1.25x net debt / EBITDA in FY2027 from 19% to 41%. Buying back $3.0bn less over three years keeps it at 20%.

The projects are **hypothetical**, sized from published segment figures, because P&G does not publish project-level data. The 1.25x limit is an assumption of this study. This is independent work, not affiliated with P&G and not investment advice.

## What is inside

| Part | Tools |
|---|---|
| Data layer with every historical figure traced to its filing | SEC EDGAR, XBRL, pandas |
| Driver-based plan to FY2031 | Python and an Excel model with live formulas |
| Budget vs actual, price-volume-mix and margin bridges | P&G's own guidance as the budget |
| Project evaluation and capital allocation | WACC, NPV, IRR, mixed-integer optimisation (HiGHS) |
| Risk and treasury | Monte Carlo, stress cases, liquidity, refinancing |
| Reporting | Power BI (TMDL, PBIR, DAX), web dashboard |

See [docs/DESIGN.md](docs/DESIGN.md) for the design.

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
python -m sca risk       # Monte Carlo, stress cases, liquidity, refinancing (data/processed/risk_*.csv, treasury_*.csv)
python -m sca powerbi    # Power BI project (powerbi/SCA.pbip)
python -m sca dashboard  # web dashboard (docs/dashboard.html)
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
- **Another $100m a year of capex is worth about $127m of NPV; $100m less costs about $132m.**
- **The selection is stable.** The same 17 projects are chosen with a WACC one point higher or lower. At two points higher, one bolt-on acquisition drops out.
- **There is almost no trade-off between value and downside in this set.** The most cautious portfolio gives up $27m of NPV to improve the worst-case average by only $8m, because the best projects are also the ones that diversify.

Scenario shocks use the volatility and correlation of P&G's own organic growth and segment margins over FY2018–FY2026. The next section extends this to the full plan.

## Risk and treasury

### Monte Carlo on the plan

10,000 paths shock volume, price, mix, currency and pre-tax margin in every segment. Sizes, correlations and persistence are estimated from P&G's own FY2018–FY2026 figures. Capital spending as a share of sales, dividends per share and buybacks stay at plan, so net debt absorbs any shortfall. The simulation also includes the cost of refinancing maturing debt, which the base plan leaves out.

| Plan | 5th percentile | Median | 95th percentile |
|---|---|---|---|
| EPS, FY2027 | $6.13 | $6.79 | $7.46 |
| EPS, FY2031 | $6.63 | $7.94 | $9.43 |
| Free cash flow, FY2027 | $13.7bn | $15.3bn | $16.9bn |
| Net debt / EBITDA, FY2031 | 0.56x | 1.02x | 1.56x |

**Check against the record.** Simulated organic growth in the first year has a standard deviation of 2.5 points; P&G's results have missed the midpoint of its July guidance by 2.3 points (root mean square, FY2017–FY2026). For EPS the simulation is wider than the record, 6.1 against 3.5 points, because it leaves out management's reactions such as cutting costs. Read the EPS range as cautious.

### The leverage limit

![Leverage with the project portfolio](docs/figures/leverage_fan.svg)

| Chance of net debt above 1.25x EBITDA | FY2027 | FY2028 | FY2029 | FY2031 |
|---|---|---|---|---|
| Plan only | 19% | 22% | 22% | 23% |
| With the step-4 portfolio, funded with debt | 41% | 46% | 43% | 34% |
| With the portfolio, funded by lower buybacks | 20% | 23% | 23% | 22% |

EBITDA is pre-tax earnings plus net interest plus depreciation and amortisation. Step 4 treats 1.25x as a limit the plan must meet. Once results vary, the debt-funded portfolio breaks it in more than 40% of the paths in FY2027–FY2029. Trimming buybacks to pay for the two bolt-ons brings the risk back to the plan's level and leaves EPS practically unchanged ($7.05 in FY2028 either way), because the after-tax cost of new debt is close to the earnings yield on the shares. Returns from the projects are not counted, which is cautious. A rough count of them (`risk_with_returns.csv`) leaves the risk with new debt at 41% in FY2027 and 43% in FY2028, then lets it fade to 37% in FY2029 and 22% in FY2031, level with the plan. So new debt about doubles the risk for two years, not permanently.

### Stress cases

| Case | EPS FY2027 | EPS FY2028 | Highest net debt / EBITDA | Same, buybacks paused from January 2027 |
|---|---|---|---|---|
| Plan | $6.78 | $7.03 | 1.16x | 1.06x |
| Input costs, FY2022 replay | $6.29 | $6.76 | 1.29x | 1.18x |
| Strong dollar, FY2023 replay | $6.29 | $6.50 | 1.35x | 1.19x |
| Price war (hypothetical, prices never recover) | $5.79 | $5.60 | 2.00x | 1.66x |
| All three together | $4.90 | $4.89 | 2.52x | 2.15x |

The pause runs to June 2028. It cannot undo what was already bought back: $1.25bn in the first quarter, and the second quarter is assumed at the same pace.

**Reverse stress.** A permanent margin loss of 1.2 points in every segment takes leverage to 1.25x; 2.4 points takes it to 1.5x. It takes 5.5 points before free cash flow only just covers the dividend.

### Treasury

- **Liquidity.** Suppose bond and commercial-paper markets closed for the twelve months from June 2026. Cash, free cash flow and the undrawn $8bn credit facility would cover every maturity, the dividend, the Thorne purchase and the buybacks 1.08 times, a surplus of $2.4bn. Without the $4.8bn facility that must be renewed each October, there would be a $2.4bn gap, which pausing buybacks from January just closes ($84m to spare). With the full facility, the price war just breaks even and the combined stress leaves a $2.2bn gap; pausing buybacks closes both, the second with only $0.3bn to spare.
- **Refinancing.** $16.8bn of long-term debt matures by FY2031. It carries about 3.3% on average; rolling it at 5.72% adds $78m of interest in FY2027 and $379m in FY2031, about $0.13 of EPS.
- **Credit quality.** Operating income covers interest 22.5 times. In Damodaran's coverage bands that is the AAA range, but it is a rough proxy: P&G is rated Aa3/AA−, and the rating agencies also weigh debt levels and shareholder payouts.

### Signals that would change the advice

These thresholds are solved from the model for the recommended plan, which pays for the projects with lower buybacks.

| Signal | Level | Response |
|---|---|---|
| Pre-tax margin for the rest of FY2027 | 20.7%, against 22.3% in the plan | Pause buybacks: leverage would reach 1.25x in FY2027. The pause takes it to 1.21x, and to 0.98x in FY2028 |
| Leverage above 1.25x with buybacks paused | Still true for FY2028 in the price war (1.42x, peaking at 1.78x) | Stop projects that have not started, except compliance; the peak falls to 1.63x |
| Cost of capital | 9.3%, against 8.32% | Drop the prestige skin-care acquisition, whose NPV reaches zero |
| Project budget | $100m a year more | Build the greenfield diaper plant instead of upgrading lines and re-time three projects, for $127m more NPV |

Holding every optional project until FY2029 would cost about $154m of NPV, after re-optimising within the same budget.

## Power BI report

![Plan page](docs/figures/powerbi_plan.png)

Open [`powerbi/SCA.pbip`](powerbi) in Power BI Desktop and click **Refresh**. The data is stored in the model files, so there is no path or login to set up.

| Page | Question it answers |
|---|---|
| Summary | Can P&G afford its plan, and how should new projects be paid for? |
| Performance | What drove sales and gross margin, and how did results compare with guidance? |
| Plan | How do segments and cash develop to FY2031, and what must the rest of FY2027 deliver? |
| Capital allocation | Which hypothetical projects get funded under each method? NPV is recalculated in DAX from the cash flows when the discount rate changes |
| Risk and treasury | How often is the debt limit passed, and what do the stress cases do to EPS, leverage and liquidity? |
| Model checks | Do eleven key figures agree between Python and DAX? |

The project is generated by [`sca/powerbi`](sca/powerbi) as text: the model in TMDL and the report in PBIR. Tests check that every field and measure used exists, that visuals fit the page without overlapping, and that the files match the pipeline.

## License

MIT, see [LICENSE](LICENSE). It does not cover Microsoft's default Power BI theme (`sca/powerbi/base_theme.json` and its copy `CY24SU10.json` in the report), which remains Microsoft's.
