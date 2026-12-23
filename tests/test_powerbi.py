"""Checks on the generated Power BI files. They run on the files in the repo, so they work without the SEC downloads."""
import json
import re
from itertools import combinations
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "powerbi"
MODEL, REPORT = ROOT / "SCA.SemanticModel" / "definition", ROOT / "SCA.Report" / "definition"


def parse_model():
    columns, measures = {}, {}
    for f in (MODEL / "tables").glob("*.tmdl"):
        text = f.read_text(encoding="utf-8")
        table = re.search(r"^table (?:'(.+)'|(\S+))$", text, re.M)
        table = table[1] or table[2]
        columns[table] = {a or b for a, b in re.findall(r"^\tcolumn (?:'(.+)'|(\S+))$", text, re.M)}
        for a, b, body in re.findall(r"^\tmeasure (?:'(.+?)'|(\S+)) =(.*?)(?=^\t\t[a-z]\w+: )", text, re.M | re.S):
            measures[a or b] = body
    return columns, measures


COLUMNS, MEASURES = parse_model()
VISUALS = [json.loads(p.read_text(encoding="utf-8")) | {"_page": p.parents[2].name} for p in sorted(REPORT.glob("pages/*/visuals/*/visual.json"))]


def test_every_dax_reference_exists():
    assert len(MEASURES) > 40
    for name, body in MEASURES.items():
        assert body.count("(") == body.count(")"), name
        for table, col in re.findall(r"'([^']+)'\[([^\]]+)\]", body):
            assert col in COLUMNS[table], f"{name}: '{table}'[{col}]"
        for ref in re.findall(r"(?<!['\w])\[([^\]]+)\]", body):
            assert ref in MEASURES, f"{name}: [{ref}]"


def test_relationships_point_at_unique_keys():
    text = (MODEL / "relationships.tmdl").read_text(encoding="utf-8")
    ends = re.findall(r"(fromColumn|toColumn): (?:'(.+?)'|(\w+))\.(?:'(.+?)'|(\w+))$", text, re.M)
    assert len(ends) % 2 == 0 and ends
    for side, t1, t2, c1, c2 in ends:
        table, col = t1 or t2, c1 or c2
        assert col in COLUMNS[table]
        if side == "toColumn":
            assert re.search(rf"column '?{re.escape(col)}'?\n(?:\t\t.*\n)*?\t\tisKey\n", (MODEL / "tables" / f"{table}.tmdl").read_text(encoding="utf-8"))


def _refs(node):
    if isinstance(node, dict):
        for kind in ("Column", "Measure"):
            x = node.get(kind)
            if isinstance(x, dict) and "Property" in x:
                yield kind, x["Expression"]["SourceRef"].get("Entity"), x["Property"]
        for v in node.values():
            yield from _refs(v)
    elif isinstance(node, list):
        for v in node:
            yield from _refs(v)


def test_every_field_in_the_report_exists():
    seen = 0
    for v in VISUALS:
        for kind, entity, prop in _refs(v):
            seen += 1
            if kind == "Measure":
                assert prop in MEASURES, (v["name"], prop)
            elif entity:
                assert prop in COLUMNS[entity], (v["name"], entity, prop)
    assert seen > 80


def test_selectors_name_a_field_used_by_the_visual():
    for v in VISUALS:
        used = {p["queryRef"] for r in v["visual"].get("query", {}).get("queryState", {}).values() for p in r["projections"]}
        for objs in v["visual"].get("objects", {}).values():
            for o in objs:
                target = o.get("selector", {}).get("metadata")
                assert target is None or target in used, (v["name"], target)


@pytest.mark.parametrize("page", sorted({v["_page"] for v in VISUALS}))
def test_visuals_fit_the_page_and_do_not_overlap(page):
    boxes = [(v["name"], *(v["position"][k] for k in ("x", "y", "width", "height"))) for v in VISUALS if v["_page"] == page]
    for n, x, y, w, h in boxes:
        assert x >= 0 and y >= 0 and x + w <= 1280 and y + h <= 720, n
    for (n, x, y, w, h), (k, a, b, c, d) in combinations(boxes, 2):
        assert x + w <= a or a + c <= x or y + h <= b or b + d <= y, (n, k)


def test_interactions_name_visuals_on_the_page():
    for p in REPORT.glob("pages/*/page.json"):
        names = {v["name"] for v in VISUALS if v["_page"] == p.parent.name}
        for link in json.loads(p.read_text(encoding="utf-8")).get("visualInteractions", []):
            assert {link["source"], link["target"]} <= names


def test_files_match_the_pipeline(tmp_path):
    from sca.config import PROCESSED_DIR

    if not (PROCESSED_DIR / "risk_stress.csv").exists():
        pytest.skip("run the pipeline first")
    from sca.powerbi.build import write_project

    write_project(tmp_path)
    for f in tmp_path.rglob("*"):
        if f.is_file():
            assert f.read_bytes() == (ROOT / f.relative_to(tmp_path)).read_bytes(), f"{f.name} is out of date: run python -m sca powerbi"


def _rows(table):
    text = (MODEL / "tables" / f"{table}.tmdl").read_text(encoding="utf-8")
    return [json.loads("[" + line.strip().rstrip(",")[1:-1] + "]") for line in text.splitlines() if re.match(r"\t+ +\{.+\},?$", line)]


def test_portfolio_npv_from_the_files_matches_the_expected_figures():
    """Same arithmetic as the DAX measures [Project NPV] and [Funded NPV], on the numbers stored in the model."""
    flows, funded = _rows("Project Cash Flows"), _rows("Funded Projects")
    expected = {r[1]: r[2] for r in _rows("Model Checks")}
    wacc = float(re.search(r"([\d.]+) \+ SELECTEDVALUE", MEASURES["Discount rate"])[1])
    growth = float(re.search(r"Rate - ([\d.]+)", MEASURES["Project NPV"])[1])

    def portfolio(method, rate):
        npv = lambda pid: sum((cf + tail / (rate - growth)) / (1 + rate) ** y for i, y, cf, tail in flows if i == pid)
        return sum(npv(pid) / (1 + rate) ** (start - 2027) for m, pid, start in funded if m == method)

    assert portfolio("Optimiser", wacc) == pytest.approx(expected["Portfolio NPV, optimiser, $m"], abs=0.005)
    assert portfolio("Ranked by IRR", wacc) == pytest.approx(expected["Portfolio NPV, ranked by IRR, $m"], abs=0.005)
    assert portfolio("Optimiser", wacc + 0.01) == pytest.approx(expected["Portfolio NPV, optimiser, WACC +1 point, $m"], abs=0.005)


def test_prior_year_measures_avoid_names_dax_rejects():
    """Power BI refused the growth measures when their variables were called Before and LastYear."""
    names = {v for body in MEASURES.values() for v in re.findall(r"\bVAR (\w+)", body)}
    assert names and not names & {"Before", "LastYear"}
