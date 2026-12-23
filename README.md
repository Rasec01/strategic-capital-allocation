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

> **Status: step 1 of 7, data layer.** Every historical figure is cited to its filing. See [docs/DESIGN.md](docs/DESIGN.md) for the full plan.

## Quick start

```bash
pip install -r requirements.txt
export SEC_USER_AGENT="Your Name you@example.com"   # SEC fair-access policy
python -m sca download   # ~70 MB from SEC EDGAR into data/raw/
python -m sca build      # parsed panels in data/processed/ + run manifest in runs/
python -m sca show       # budget vs actual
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
