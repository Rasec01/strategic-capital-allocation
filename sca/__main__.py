"""Command line: python -m sca <command>

  download   fetch P&G filings from SEC EDGAR into data/raw (needs SEC_USER_AGENT)
  build      parse them into data/processed and write a run manifest
  show       print the budget-vs-actual table
  plan       base-case FY2027–FY2031 plan: CSV + Excel model with live formulas
  perform    budget vs actual in dollars, price-volume-mix and margin bridges, FY2027 tracking, charts
  allocate   evaluate hypothetical projects (NPV, IRR, ROIC, EVA) and choose the portfolio with a MILP
  risk       Monte Carlo on the plan, stress cases, liquidity, refinancing and financing mix
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone

import pandas as pd

from .config import PROCESSED_DIR, RAW_DIR, ROOT, RUNS_DIR, cik10


def _sha(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download() -> None:
    from .data.edgar import annual_and_earnings_filings, download_companyfacts, download_filing_documents, download_submissions

    download_companyfacts()
    download_submissions()
    done = download_filing_documents(annual_and_earnings_filings())
    n10k = sum(f["form"] == "10-K" for f in done)
    print(f"companyfacts + {n10k} annual reports (XBRL) + {len(done) - n10k} earnings releases -> data/raw/")


def build() -> dict:
    from .data.facts import group_panel, load_companyfacts, wide
    from .data.guidance import actuals_panel, guidance_panel
    from .data.register import REGISTER, budget_vs_actual, build_register
    from .data.releases import drivers_panel
    from .data.segments import segment_panel

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    facts_path = RAW_DIR / f"companyfacts_CIK{cik10()}.json"
    group = group_panel(load_companyfacts(facts_path))
    segments = segment_panel()
    drivers = drivers_panel()
    guidance = guidance_panel()
    actuals = actuals_panel()
    register = build_register(guidance)
    bva = budget_vs_actual(register, actuals, wide(group))

    outputs = {
        "group_panel.csv": group, "segment_panel.csv": segments, "sales_drivers.csv": drivers,
        "guidance_all.csv": guidance, "actuals.csv": actuals, "budget_vs_actual.csv": bva,
    }
    for name, df in outputs.items():
        df.to_csv(PROCESSED_DIR / name, index=False)
    # the reviewed register is versioned in the repo; a rebuild must reproduce it exactly
    fresh = register.to_csv(index=False)
    if REGISTER.exists() and REGISTER.read_text() != fresh:
        print("WARNING: guidance register differs from the reviewed version in data/reference/")

    manifest = {
        "run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code_version": _git(),
        "python": sys.version.split()[0], "platform": platform.platform(),
        "inputs": {"companyfacts": _sha(facts_path),
                   "filings_manifest": _sha(RAW_DIR / "filings" / "manifest.json")},
        "outputs": {n: {"rows": len(df), "sha256": _sha(PROCESSED_DIR / n)} for n, df in outputs.items()},
    }
    run_dir = RUNS_DIR / manifest["run_utc"].replace(":", "")
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    for n, o in manifest["outputs"].items():
        print(f"{n:24s} {o['rows']:5d} rows")
    return manifest


def plan() -> None:
    """Base-case plan: Python projection + Excel model with live formulas (recalculated so values show everywhere)."""
    import shutil

    from .model.calibrate import base_case
    from .model.excel import write_workbook
    from .model.plan import project
    from .model.recalc import recalculate, soffice

    a = base_case()
    df = project(a)
    df.to_csv(PROCESSED_DIR / "plan_base.csv", index=False)
    xlsx = write_workbook(a, PROCESSED_DIR / "plan_base.xlsx")
    if soffice():
        shutil.copy(recalculate(xlsx), xlsx)  # keeps the formulas, adds cached values for viewers
    g = df[df["scope"] == "Group"].pivot(index="item", columns="fy", values="value")
    pd.set_option("display.width", 200)
    print(g.loc[["sales", "sales_growth", "ebt", "eps", "fcf", "fcf_productivity", "capex_pct_sales", "net_debt", "net_debt_to_ebitda"]].round(2).to_string())
    print(f"\nworkbook: {xlsx}")


def perform() -> None:
    """Step 3 tables (data/processed/perf_*.csv) and charts (docs/figures)."""
    from .data.facts import wide
    from .data.quarters import quarterly_segments
    from .model.calibrate import base_case
    from .model.plan import project
    from .performance import charts, gross_margin, pvm, segment_margin, tracker, variance

    read = lambda n: pd.read_csv(PROCESSED_DIR / n)
    quarters, segments, group = quarterly_segments(), read("segment_panel.csv"), wide(read("group_panel.csv"))
    qp = pvm.quarterly_pvm(quarters, read("sales_drivers.csv"))
    ap_ = pvm.annual_pvm(qp)
    eps = variance.core_eps_panel()
    bva, eps_s = read("budget_vs_actual.csv"), eps.set_index("fy")["core_eps"]
    var = pd.concat([variance.variance_table(bva, eps_s, group, s) for s in ("initial", "final")], ignore_index=True)
    a = base_case()
    trk = tracker.track(quarters, project(a), 2027, tracker.acquired_sales(a))
    gm = gross_margin.annual_gross_margin(quarters)
    out = {"perf_quarterly_segments": quarters, "perf_pvm_quarterly": qp, "perf_pvm_annual": ap_, "perf_core_eps": eps,
           "perf_variance": var, "perf_gross_margin_quarterly": gross_margin.quarterly_gross_margin(),
           "perf_gross_margin_annual": gm, "perf_segment_margin": segment_margin.cost_bridge(segments),
           "perf_margin_rate_mix": segment_margin.rate_mix(segments), "perf_tracker": trk}
    for name, df in out.items():
        df.to_csv(PROCESSED_DIR / f"{name}.csv", index=False)
        print(f"{name:30s} {len(df):5d} rows")
    charts.write_all(ap_, gm, group)
    pd.set_option("display.width", 220)
    print("\n" + trk[["segment", "plan_growth", "ytd_growth", "required_growth", "required_growth_ex_acquisitions",
                      "ytd_margin", "required_margin", "py_rest_margin"]].round(1).to_string(index=False))


def allocate() -> None:
    """Step 4: project measures, optimal portfolio against ranked lists, sensitivities, downside frontier, workbook."""
    import dataclasses
    import shutil

    from .capital import optimise as o
    from .capital.evaluate import measures
    from .capital.excel import write_workbook
    from .capital.inputs import load
    from .capital.scenarios import history, simulate
    from .model.recalc import recalculate, soffice

    projects, ctx, budget, w = load()
    m = pd.DataFrame([measures(p, ctx) for p in projects]).set_index("id", drop=False)
    v = m["npv"].to_numpy()
    org, margin = history(pd.read_csv(PROCESSED_DIR / "sales_drivers.csv"), pd.read_csv(PROCESSED_DIR / "segment_panel.csv"))
    scen = simulate(projects, ctx, org, margin)
    best = o.optimise(projects, v, ctx.wacc, budget, scen)

    def row(name, p, **extra):
        return {"portfolio": name, "npv": p.npv, "downside_10pct": p.downside, "capex": sum(p.capex.values()),
                "acquisitions": sum(p.acquisitions.values()), "projects": len(p.starts),
                "starts": " ".join(f"{i}:{y}" for i, y in p.starts.items())} | extra

    rows = [row("optimiser", best)]
    rows += [row(f"ranked by {k}", o.greedy(projects, m[k].to_dict(), v, ctx.wacc, budget, scen)) for k in ("irr", "pi", "npv")]
    sens = []
    for d in (-200, -100, 100, 200, 400):
        p = o.optimise(projects, v, ctx.wacc, budget, extra_pool=d)
        sens.append(row(f"capex pool {d:+d}m a year", p, npv_change=p.npv - best.npv))
    for r in (-0.01, 0.01, 0.02):
        c2 = dataclasses.replace(ctx, wacc=ctx.wacc + r)
        v2 = pd.Series([measures(p, c2)["npv"] for p in projects]).to_numpy()
        p = o.optimise(projects, v2, c2.wacc, budget)
        sens.append(row(f"WACC {r * 100:+.0f} pt", p, npv_change=p.npv - best.npv))
    front = [row(f"frontier {i}", p) for i, p in enumerate(o.frontier(projects, v, ctx.wacc, budget, scen, points=4))]
    m["start"] = m["id"].map(best.starts)
    for name, df in {"cap_projects": m, "cap_portfolios": pd.DataFrame(rows), "cap_sensitivity": pd.DataFrame(sens),
                     "cap_frontier": pd.DataFrame(front)}.items():
        df.to_csv(PROCESSED_DIR / f"{name}.csv", index=False)
    xlsx = write_workbook(projects, ctx, budget, w, best.starts, PROCESSED_DIR / "capital_projects.xlsx")
    if soffice():
        shutil.copy(recalculate(xlsx), xlsx)
    pd.set_option("display.width", 220)
    print(f"WACC {ctx.wacc:.2%}   HYPOTHETICAL projects\n")
    print(m[["name", "type", "capex", "npv", "irr", "pi", "roic_year5", "start"]].round(3).to_string())
    print("\n" + pd.DataFrame(rows).drop(columns="starts").round(0).to_string(index=False))
    print("\n" + pd.DataFrame(sens)[["portfolio", "npv", "npv_change", "projects"]].round(0).to_string(index=False))
    print(f"\nworkbook: {xlsx}")


def risk() -> None:
    """Step 5: risk and treasury. Needs `perform` (quarterly segments) and `allocate` (project spending) to have run."""
    import numpy as np

    from .capital.inputs import LEVERAGE_CEILING, SPEND_YEARS, load
    from .capital.optimise import describe
    from .model.calibrate import base_case
    from .model.plan import YEARS
    from .performance.charts import leverage_fan
    from .risk import simulate as si, stress as st, treasury as tr, triggers as tg

    read = lambda n: pd.read_csv(PROCESSED_DIR / n)
    a = base_case()
    projects, ctx, budget, w = load()
    new_rate = w.risk_free + w.credit_spread
    best = dict(x.split(":") for x in read("cap_portfolios.csv").iloc[0]["starts"].split())
    chosen = describe(projects, {k: int(v) for k, v in best.items()}, np.zeros(len(projects)), ctx.wacc)
    spend = np.cumsum([chosen.capex[y] + chosen.acquisitions[y] - budget.pool_plan[y] for y in SPEND_YEARS])
    extra = np.append(spend, spend[-1])[: len(YEARS)]  # cumulative borrowing beyond the plan
    refi = tr.refinancing(new_rate)
    kw = {"extra_interest": refi["extra_interest"].to_numpy(), "debt_rate": new_rate}

    model = si.fit(read("sales_drivers.csv"), read("perf_quarterly_segments.csv"), read("segment_panel.csv"))
    shocks = si.draw(model)
    cut = np.diff(np.append(0, np.maximum(extra, 0)))
    lower = [b - max(c, 0) for b, c in zip(a.buybacks, cut)]
    runs = {"plan": si.run(a, shocks, **kw), "portfolio, funded with debt": si.run(a, shocks, extra_debt=extra, **kw),
            "portfolio, funded by lower buybacks": si.run(a, shocks, extra_debt=extra, buybacks=lower, **kw)}
    prob = []
    for name, r in runs.items():
        for t, y in enumerate(YEARS):
            prob.append({"run": name, "fy": y, "leverage_above_1.25x": (r["leverage"][:, t] > 1.25).mean(), "leverage_above_1.5x": (r["leverage"][:, t] > 1.5).mean(),
                         "fcf_below_dividends": (r["fcf"][:, t] < r["dividends"][:, t]).mean(), "median_eps": np.median(r["eps"][:, t])})
    prob = pd.DataFrame(prob)
    dist = pd.concat([si.summary(r).assign(run=n) for n, r in runs.items()], ignore_index=True)
    scen = st.cases(a, read("sales_drivers.csv"), read("segment_panel.csv"))
    stress = st.table(a, scen, **kw)
    rev = pd.DataFrame([{"limit": lab, "permanent_margin_loss_points": st.reverse(a, m, l, **kw)} for lab, m, l in (
        ("net debt / EBITDA reaches 1.25x", "leverage", 1.25), ("net debt / EBITDA reaches 1.5x", "leverage", 1.5),
        ("net debt / EBITDA reaches 2.0x", "leverage", 2.0), ("free cash flow only just covers the dividend", "dividend_cover", 1.0))])
    liq = tr.liquidity(a, {k: si.run(a, s, **kw) for k, s in scen.items()})
    mix = tr.financing_mix(a, sum(chosen.acquisitions.values()), new_rate)
    cover, proxy = tr.rating_proxy(tr.OPERATING_INCOME_FY2026, tr.INTEREST_FY2026)
    bva = read("budget_vs_actual.csv")
    miss = lambda m: float(np.sqrt((((bva["actual"] - (bva["initial_low"] + bva["initial_high"]) / 2)[bva["metric"] == m]).dropna() ** 2).mean()))
    check = pd.DataFrame([
        {"measure": "organic sales growth, points", "simulated_sd": runs["plan"]["organic"][:, 0].std(), "actual_miss_vs_guidance": miss("organic_sales_growth")},
        {"measure": "EPS growth, points", "simulated_sd": (runs["plan"]["eps"][:, 0] / a.base_eps * 100).std(), "actual_miss_vs_guidance": miss("core_eps_growth")}])
    starts = {k: int(v) for k, v in best.items()}
    in_plan, at_limit = tg.margin_for_limit(a, extra, lower, read("perf_tracker.csv").set_index("segment").loc["Group"], **kw)
    by_id = {p.id: p for p in projects}
    trig = pd.DataFrame([("margin of the remaining quarters in the plan, %", in_plan), ("margin of the remaining quarters at 1.25x, %", at_limit),
                         ("cost of capital at which the prestige brand adds nothing, %", 100 * tg.break_even_wacc(by_id["P12"], ctx)),
                         ("cost of capital at which the consumer-health brand adds nothing, %", 100 * tg.break_even_wacc(by_id["P17"], ctx)),
                         ("NPV lost by delaying the optional FY2028 projects a year, $m", tg.delay_cost(projects, starts, budget, ctx)[0])], columns=["signal", "value"])
    reply = tg.responses(a, scen, projects, starts, budget, ctx.wacc, **kw)
    earned, more = tg.project_returns(projects, starts, ctx)
    over = lambda e, b=None: (lambda r: (r["net_debt"] / (r["ebitda"] + more) > LEVERAGE_CEILING).mean(axis=0))(si.run(a, shocks, extra_debt=e, buybacks=b, **kw))
    counted = pd.DataFrame({"fy": YEARS, "plan": (runs["plan"]["leverage"] > LEVERAGE_CEILING).mean(axis=0), "funded with debt": over(extra - earned),
                            "funded by lower buybacks": over(extra - earned, lower)})
    for name, df in {"risk_with_returns": counted, "risk_triggers": trig, "risk_responses": reply, "risk_distribution": dist, "risk_probabilities": prob, "risk_stress": stress, "risk_reverse_stress": rev, "risk_check": check,
                     "treasury_refinancing": refi, "treasury_liquidity": liq, "treasury_financing_mix": mix}.items():
        df.to_csv(PROCESSED_DIR / f"{name}.csv", index=False)
    leverage_fan(dist[dist["run"] == "portfolio, funded with debt"], LEVERAGE_CEILING)
    pd.set_option("display.width", 230, "display.max_columns", 30)
    show_ = lambda t, d: print(f"\n{t}\n" + d.round(3).to_string(index=False))
    print(f"persistence: growth {model.rho_growth:.2f}, margin {model.rho_margin:.2f}; interest cover {cover:.1f}x (proxy band {proxy})")
    show_("Simulation against P&G's record", check)
    show_("Plan distribution", dist[(dist["run"] == "plan") & dist["item"].isin(["eps", "fcf", "leverage"])].drop(columns="run"))
    show_("Probabilities", prob)
    show_("Stress cases", stress)
    show_("Reverse stress", rev)
    show_("Refinancing", refi)
    show_("Liquidity, 12 months, markets closed", liq[["case", "response", "surplus_without_364d", "surplus", "coverage"]])
    show_("Paying for the bolt-ons", mix)
    show_("Signals that would change the advice", trig)
    show_("Peak leverage of the recommended plan by response", reply)
    show_("Chance of passing 1.25x when project returns are counted", counted)


def powerbi() -> None:
    """Step 6: write the Power BI project from the processed tables."""
    from .powerbi.build import write_project

    print(f"open in Power BI Desktop: {write_project()}")


def dashboard() -> None:
    """Step 7: write the web dashboard."""
    from .dashboard import write

    print(f"open in a browser: {write()}")


def show() -> None:
    pd.set_option("display.width", 200)
    b = pd.read_csv(PROCESSED_DIR / "budget_vs_actual.csv")
    print(b.to_string(index=False))


def _git() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip() or None
    except Exception:
        return None


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="sca")
    ap.add_argument("cmd", choices=["download", "build", "show", "plan", "perform", "allocate", "risk", "powerbi", "dashboard"])
    a = ap.parse_args(argv)
    {"download": download, "build": build, "show": show, "plan": plan, "perform": perform, "allocate": allocate, "risk": risk, "powerbi": powerbi, "dashboard": dashboard}[a.cmd]()


if __name__ == "__main__":
    main()
