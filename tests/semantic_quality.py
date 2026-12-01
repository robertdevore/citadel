"""Measure ranked search, exact source references, and no-hit behavior on fixed synthetic corpora."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
from time import monotonic

from integration import CitadelTests
from intelligence_quality import rates, score

FIXTURE = Path(__file__).resolve().parents[1] / "evals/fixtures/semantic-retrieval-quality.json"
MODES = ("exact", "semantic", "hybrid")


def evaluate(mode, split, fixture_path, data):
    case = CitadelTests()
    try:
        case.setUp()
        originals = {}
        for name, entry in data["documents"].items():
            body = data["documents"][entry.get("copy_of", name)]["body"]
            scope = case.other if entry.get("different_compartment") else case.scope
            record = case.document(title=entry["title"], source=body, compartment=scope)
            originals[record["id"]] = (name, body, record)
        case.call("offline-set", offline=True, confirmed=True)
        for scope in (case.scope, case.other):
            coverage = case.call("semantic-refresh", compartment=scope, confirmed=True, limit=16)
            if coverage["complete"] != coverage["records"]:
                raise RuntimeError("fixture corpus was not fully indexed")
        modes = {}
        for current in MODES if mode == "all" else (mode,):
            rows = []
            totals = score(set(), set())
            for query in data["queries"]:
                started = monotonic()
                reply = case.call("search", mode=current, query=query["query"],
                                  collapse_duplicates=query.get("collapse", False), limit=5)
                elapsed = round((monotonic() - started) * 1000, 3)
                observed = []
                scores = []
                non_integer_offsets = 0
                for hit in reply["hits"]:
                    name, body, record = originals[hit["id"]]
                    if data["documents"][name].get("different_compartment"):
                        raise RuntimeError("search returned a protected fixture from another compartment")
                    offset, excerpt = hit["offset"], hit["excerpt"]
                    field = record["title"] if hit["field"] == "title" else body
                    integer_offset = int(offset)
                    if (integer_offset != offset or integer_offset < 0 or not excerpt or
                            excerpt != field[integer_offset:integer_offset + len(excerpt)]):
                        raise RuntimeError("invalid source excerpt")
                    non_integer_offsets += type(offset) is not int
                    if (hit["source"]["record"] != record["id"] or
                            hit["source"]["original_sha256"] != record["object"]["sha256"]):
                        raise RuntimeError("invalid source reference")
                    canonical = data["documents"][name].get("copy_of", name)
                    observed.append(canonical if query.get("collapse") else name)
                    scores.append(hit["score"])
                if len(observed) != len(set(observed)):
                    raise RuntimeError("search returned the same result identity twice")
                relevant = set(query["relevant"])
                counts = score(relevant, set(observed))
                for key, value in counts.items():
                    totals[key] += value
                rows.append({"id": query["id"], "expected": query["relevant"], "observed": observed,
                             "scores": scores, "total": reply["total"], "duplicates_skipped": reply["duplicates_skipped"],
                             "non_integer_offsets": non_integer_offsets,
                             "hard_negative": query.get("hard_negative", False), "elapsed_ms": elapsed})
            positives = [row for row in rows if row["expected"]]
            negatives = [row for row in rows if not row["expected"] and not row["hard_negative"]]
            hard = [row for row in rows if row["hard_negative"]]
            modes[current] = {"metrics_at_five": rates(totals), "positive_queries": len(positives),
                              "top_one_relevant": sum(bool(row["observed"]) and row["observed"][0] in row["expected"]
                                                      for row in positives),
                              "unrelated_queries": len(negatives), "unrelated_no_hits": sum(row["total"] == 0 for row in negatives),
                              "same_topic_unanswered_queries": len(hard),
                              "same_topic_unanswered_no_hits": sum(row["total"] == 0 for row in hard),
                              "median_ms": round(median(row["elapsed_ms"] for row in rows), 3), "queries": rows}
        return {"split": split, "fixture_sha256": hashlib.sha256(fixture_path.read_bytes()).hexdigest(), "modes": modes}
    finally:
        case.doCleanups()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("calibration", "holdout"), required=True)
    parser.add_argument("--mode", choices=(*MODES, "all"), default="all")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.mode, args.split, FIXTURE, json.loads(FIXTURE.read_text())[args.split]), indent=2))


if __name__ == "__main__":
    main()
