"""The dashboard in docs/ holds the same figures as the pipeline."""
import json
import re

import pytest

from sca.config import PROCESSED_DIR, ROOT

PAGE = (ROOT / "docs" / "dashboard.html").read_text(encoding="utf-8")
DATA = json.loads(re.search(r"^const D=(.*);$", PAGE, re.M)[1])


def test_live_npv_formula_reproduces_the_portfolio():
    """Same arithmetic as npv() in the page."""
    def npv(p, r):
        return sum((c + t / (r - DATA["g"])) / (1 + r) ** i for i, (c, t) in enumerate(zip(p["cf"], p["tail"])))

    value = {p["id"]: npv(p, DATA["wacc"]) for p in DATA["projects"]}
    total = [sum(value[i] / (1 + DATA["wacc"]) ** (y - 2027) for i, y in m["starts"]) for m in DATA["methods"]]
    assert total == pytest.approx([2444.4, 2301.0, 2273.1, 2273.1], abs=0.6)
    assert total[0] == max(total)


def test_page_needs_no_other_server_for_its_data():
    assert "fetch(" not in PAGE and "<script src" not in PAGE


def test_page_is_up_to_date():
    if not (PROCESSED_DIR / "risk_triggers.csv").exists():
        pytest.skip("run the pipeline first")
    from sca.dashboard import data

    assert DATA == json.loads(json.dumps(data()))
