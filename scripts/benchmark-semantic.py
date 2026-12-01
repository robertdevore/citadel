#!/usr/bin/env python3
"""Measure scoped semantic ranking on a small synthetic offline corpus."""
import importlib.util
import json
from pathlib import Path
from statistics import median
from time import monotonic

REPO = Path(__file__).resolve().parents[1]
FIXTURE = [
    ("Medical shift", "Doctors perform surgery and nurses monitor recovery.", "Surgeons operate on injured patients."),
    ("Astronomy bulletin", "A comet travels past a distant star and beyond its orbit.",
     "An icy celestial body nears the sun."),
    ("Music rehearsal", "Musicians practice a symphony for a public concert.",
     "The orchestra prepares for a musical performance."),
    ("Harbor conditions", "Fishermen secure their boats before the storm reaches shore.",
     "Crews tie vessels at the dock ahead of bad weather."),
    ("Kitchen log", "Bakers make bread by kneading dough and using an oven.", "Mix and cook a loaf in the kitchen."),
    ("Fire crew", "Firefighters extinguish a blaze in an apartment building.",
     "Emergency crews put out flames in a residential tower."),
]


def main():
    spec = importlib.util.spec_from_file_location("integration", REPO / "tests/integration.py")
    integration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(integration)
    case = integration.CitadelTests()
    try:
        case.setUp()
        for title, source, _ in FIXTURE:
            case.document(title=title, source=source)
        case.call("offline-set", offline=True, confirmed=True)
        started = monotonic()
        coverage = case.call("semantic-refresh", confirmed=True, limit=16)
        refresh_ms = round((monotonic() - started) * 1000, 3)
        rankings = {}
        for mode in ("exact", "semantic", "hybrid"):
            outcomes = []
            for expected, _, query in FIXTURE:
                started = monotonic()
                result = case.call("search", mode=mode, query=query, limit=3)
                milliseconds = round((monotonic() - started) * 1000, 3)
                titles = [hit["title"] for hit in result["hits"]]
                outcomes.append({"query": query, "expected": expected, "top_three": titles,
                                 "rank": titles.index(expected) + 1 if expected in titles else None,
                                 "elapsed_ms": milliseconds})
            rankings[mode] = {"cases": outcomes, "top_one": sum(row["rank"] == 1 for row in outcomes),
                              "top_three": sum(row["rank"] is not None for row in outcomes),
                              "median_ms": round(median(row["elapsed_ms"] for row in outcomes), 3)}
        fixtures = [{"title": title, "source": source, "query": query} for title, source, query in FIXTURE]
        print(json.dumps({"coverage": coverage, "refresh_ms": refresh_ms, "fixture": fixtures,
                          "ranks": rankings}, indent=2))
    finally:
        case.doCleanups()


if __name__ == "__main__":
    main()
