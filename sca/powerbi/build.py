"""Builds the Power BI project in powerbi/. Everything in that folder is generated: change the code, not the files."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from ..config import ROOT
from . import model, report
from .tables import build as build_tables

NAME = "SCA"
OUT = ROOT / "powerbi"


def write_project(out: Path = OUT) -> Path:
    tables = build_tables()
    for part in (f"{NAME}.SemanticModel", f"{NAME}.Report"):
        shutil.rmtree(out / part, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    model.write(out / f"{NAME}.SemanticModel", tables, model.measures())
    report.write(out / f"{NAME}.Report", f"{NAME}.SemanticModel", tables, (Path(__file__).parent / "base_theme.json").read_text(encoding="utf-8"))
    pbip = out / f"{NAME}.pbip"
    pbip.write_text(json.dumps({"version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}], "settings": {"enableAutoRecovery": True}}, indent=2) + "\n",
                    encoding="utf-8", newline="\n")
    (out / ".gitignore").write_text("**/.pbi/localSettings.json\n**/.pbi/cache.abf\n", encoding="utf-8", newline="\n")
    return pbip
