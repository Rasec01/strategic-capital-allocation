"""Writes docs/dashboard.html: one self-contained page with the model's results inside."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .config import PROCESSED_DIR, ROOT

OUT = ROOT / "docs" / "dashboard.html"
CASES = {"plan": "Base plan", "input costs (FY2022 replay)": "Input costs, as in FY2022", "strong dollar (FY2023 replay)": "Strong dollar, as in FY2023",
         "price war (hypothetical)": "Price war (hypothetical)", "combined": "All three together"}


def data() -> dict:
    from .capital.inputs import LEVERAGE_CEILING, load
    from .capital.projects import BOLT_ON
    from .powerbi.tables import FUNDING, METHODS, build

    t = {k: v.df for k, v in build().items()}
    _, ctx, _, _ = load()
    r = lambda x, n=4: round(float(x), n)
    rng = t["Simulated Range"].merge(t["Limit Breach"], on=["Fiscal year", "Funding"])
    med = rng[rng["Simulated metric"].str.startswith("Earnings")].set_index(["Funding", "Fiscal year"])["P50"]
    lev = rng[rng["Simulated metric"].str.startswith("Net debt")]
    fan = [[{"fy": int(x["Fiscal year"]), **{f"p{q}": r(x[f"P{q}"]) for q in (5, 25, 50, 75, 95)}, "over": r(x["Above 1.25x"]), "eps": r(med[f, x["Fiscal year"]])}
            for _, x in lev[lev["Funding"] == f].iterrows()] for f in FUNDING.values()]
    flows = t["Project Cash Flows"].groupby("Project ID")
    projects = [{"id": x["Project ID"], "name": x["Project"], "type": x["Type"], "inv": r(x["Investment"], 1),
                 "cf": [r(v, 3) for v in flows.get_group(x["Project ID"])["Cash flow"]], "tail": [r(v, 3) for v in flows.get_group(x["Project ID"])["Perpetuity cash flow"]]}
                for _, x in t["Projects"].iterrows()]
    funded = t["Funded Projects"]
    methods = [{"name": m, "starts": [[a, int(b)] for a, b in funded[funded["Selection method"] == m][["Project ID", "Start year"]].to_numpy()]} for m in METHODS.values()]
    resp = pd.read_csv(PROCESSED_DIR / "risk_responses.csv")
    stress = [{"name": n, "lev": [r(v) for v in resp[resp["case"] == c]["peak_leverage"]]} for c, n in CASES.items()]
    b = t["Sales Bridge"].sort_values("Driver order")
    drivers = list(b["Driver"].unique())
    bridge = [[int(y), s, [r(v, 1) for v in g["Change in sales"]]] for (y, s), g in b.groupby(["Fiscal year", "Segment"])]
    trig = pd.read_csv(PROCESSED_DIR / "risk_triggers.csv")["value"].tolist()
    sens = t["Sensitivity"].set_index("What changes")["Change in NPV"]
    war = resp[resp["case"].str.startswith("price war")]["peak_leverage"].iloc[-1]
    signals = [[f"The margin for the rest of FY2027 is heading for {trig[1]:.1f}%, against {trig[0]:.1f}% in the plan", "Pause buybacks: at that margin leverage reaches the limit this year, and a pause brings it below 1.0x the next"],
               ["Leverage for FY2028 stays above the limit even with buybacks paused, as in a price war", f"Stop projects that have not started, except compliance. A price war would still peak near {war:.1f}x"],
               [f"The cost of capital reaches {trig[2]:.1f}%, against {100 * ctx.wacc:.2f}% today", "Drop the prestige skin-care acquisition, which then adds no value"],
               ["The project budget grows by $100m a year", f"Build the greenfield diaper plant instead of upgrading lines, and re-time three projects: ${sens['Budget +$100m']:.0f}m more value"]]
    return {"wacc": ctx.wacc, "g": BOLT_ON["terminal_growth"], "limit": LEVERAGE_CEILING, "fan": fan, "projects": projects, "methods": methods, "stress": stress,
            "drivers": drivers, "bridge": bridge, "signals": signals}


def write(out: Path = OUT) -> Path:
    page = (Path(__file__).parent / "dashboard_template.html").read_text(encoding="utf-8")
    out.write_text(page.replace("__DATA__", json.dumps(data(), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")), encoding="utf-8", newline="\n")
    return out
