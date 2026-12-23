"""Hypothetical investment projects, sized from P&G's published segment figures.

P&G does not disclose project-level data. Every project here is ILLUSTRATIVE: its size is a share of the
segment's FY2026 capital spending, its margin is the segment's own FY2026 EBITDA margin, and the rest are
labelled assumptions. Results show how the method works; they say nothing about P&G's real projects.
"""
from __future__ import annotations

from dataclasses import dataclass, field

SEG = {"BFF": "Baby, Feminine & Family Care", "FHC": "Fabric & Home Care", "BEA": "Beauty", "GRO": "Grooming",
       "HC": "Health Care", "CORP": "Corporate"}

# assumptions by project type: share of full run-rate reached in each operating year, operating life, sd of delivered benefits
TYPES = {
    "capacity": {"ramp": (0.3, 0.7, 1.0), "life": 12, "sd": 0.15},
    "automation": {"ramp": (0.5, 1.0), "life": 10, "sd": 0.12},
    "innovation": {"ramp": (0.3, 0.65, 1.0), "life": 10, "sd": 0.35},
    "digital": {"ramp": (0.4, 0.8, 1.0), "life": 7, "sd": 0.20},
    "compliance": {"ramp": (1.0,), "life": 12, "sd": 0.05},
    "bolt-on": {"ramp": (1.0,), "life": 10, "sd": 0.20},
}
BENEFIT_GROWTH = 0.02  # yearly growth of sales and savings after the ramp (price, assumption)
BOLT_ON = {"growth": 0.08, "fade_from": 5, "terminal_growth": 0.025, "reinvestment": 0.03}  # assumptions


@dataclass(frozen=True)
class Project:
    id: str
    name: str
    segment: str
    type: str
    capex: float  # $m, total
    phase: tuple = (0.6, 0.4)  # share of spending in the start year and the next
    sales_per_capex: float = 0.0  # run-rate incremental sales per $ of capex, net of cannibalisation
    savings_rate: float = 0.0  # run-rate pre-tax savings per $ of capex
    launch_rate: float = 0.0  # launch spending per $ of capex, expensed in the first operating year
    probability: float = 1.0  # chance of commercial success (innovation only)
    mandatory: bool = False
    exclusive: str = ""  # at most one project in a group
    requires: str = ""  # needs this project to start no later
    note: str = field(default="", compare=False)


# id, name, segment, type, share of segment FY2026 capex, kwargs
_RAW = [
    ("P01", "Diaper plant, greenfield", "BFF", "capacity", 0.35, dict(sales_per_capex=0.95, exclusive="diapers")),
    ("P02", "Diaper lines, debottlenecking", "BFF", "capacity", 0.15, dict(sales_per_capex=1.20, phase=(1.0,), exclusive="diapers")),
    ("P03", "Paper machine", "BFF", "capacity", 0.25, dict(sales_per_capex=0.80)),
    ("P04", "Converting-line automation", "BFF", "automation", 0.20, dict(savings_rate=0.24)),
    ("P05", "Premium feminine-care launch", "BFF", "innovation", 0.08, dict(sales_per_capex=2.6, launch_rate=0.6, probability=0.6)),
    ("P06", "Unit-dose laundry capacity", "FHC", "capacity", 0.28, dict(sales_per_capex=1.05)),
    ("P07", "Liquids plant automation", "FHC", "automation", 0.16, dict(savings_rate=0.25)),
    ("P08", "Habitat care expansion", "FHC", "innovation", 0.06, dict(sales_per_capex=2.8, launch_rate=0.7, probability=0.55)),
    ("P09", "Premium dish-care line", "FHC", "capacity", 0.14, dict(sales_per_capex=1.15)),
    ("P10", "Skin-care plant", "BEA", "capacity", 0.35, dict(sales_per_capex=1.15)),
    ("P11", "Hair-care automation", "BEA", "automation", 0.20, dict(savings_rate=0.22)),
    ("P12", "Prestige skin-care brand", "BEA", "bolt-on", 900.0, dict(phase=(1.0,))),
    ("P13", "Razor line renewal", "GRO", "automation", 0.30, dict(savings_rate=0.19)),
    ("P14", "Appliance platform launch", "GRO", "innovation", 0.15, dict(sales_per_capex=2.4, launch_rate=0.6, probability=0.6)),
    ("P15", "Oral-care capacity", "HC", "capacity", 0.35, dict(sales_per_capex=1.05)),
    ("P16", "Supplements capacity", "HC", "capacity", 0.15, dict(sales_per_capex=1.10)),
    ("P17", "Consumer-health brand", "HC", "bolt-on", 1500.0, dict(phase=(1.0,))),
    ("P18", "Supply-chain data platform", "CORP", "digital", 260.0, dict(savings_rate=0.28)),
    ("P19", "Network automation, wave 2", "CORP", "automation", 320.0, dict(savings_rate=0.28, requires="P18")),
    ("P20", "Water and emissions compliance", "CORP", "compliance", 240.0, dict(savings_rate=0.04, mandatory=True)),
]


def build_projects(segment_capex: dict[str, float]) -> list[Project]:
    """`segment_capex`: FY2026 capital spending by segment, $m. Sizes above 5 are dollars, below are shares."""
    out = []
    for pid, name, seg, typ, size, kw in _RAW:
        capex = size if size > 5 else round(size * segment_capex[SEG[seg]] / 5) * 5
        out.append(Project(pid, name, SEG[seg], typ, float(capex), **kw))
    return out
