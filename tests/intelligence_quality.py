"""Score annotated synthetic evidence through the ordinary Citadel request commands."""
import argparse
import base64
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import sys
import time

from integration import CitadelTests, MODEL, REPO

DATASETS = {
    "north-pier": REPO / "evals/fixtures/intelligence-quality.json",
    "holdout": REPO / "evals/fixtures/analyst-holdout.json",
    "excerpt-window": REPO / "evals/fixtures/analyst-excerpt-window.json",
    "evidence-selection": REPO / "evals/fixtures/analyst-evidence-selection.json",
    "event-holdout": REPO / "evals/fixtures/analyst-event-holdout.json",
    "direction-holdout": REPO / "evals/fixtures/analyst-direction-holdout.json",
    "attribution-holdout": REPO / "evals/fixtures/analyst-attribution-holdout.json",
    "date-identity-holdout": REPO / "evals/fixtures/analyst-date-identity-holdout.json",
}
MODELS = (MODEL, "qwen2.5-coder:3b-instruct-q4_K_M")
QUALIFICATION_MODEL = "qwen3.5:4b"


def score(expected, observed):
    return {
        "true_positive": len(expected & observed),
        "false_positive": len(observed - expected),
        "false_negative": len(expected - observed),
    }


def rates(counts):
    true = counts["true_positive"]
    returned = true + counts["false_positive"]
    expected = true + counts["false_negative"]
    return {
        **counts,
        "precision": true / returned if returned else None,
        "recall": true / expected if expected else None,
    }


def load_documents(call, documents, scope, other):
    originals = {}
    for name, source in documents.items():
        data = documents[source.get("same_bytes_as", name)]
        operation = "import-text"
        content = {"source": data["body"]}
        if filename := source.get("filename"):
            operation = "import-selected-file"
            content = {"filename": filename, "source": base64.b64encode(data["body"].encode()).decode()}
        originals[name] = call(operation, compartment=other if source.get("different_compartment") else scope,
                               title=source["title"], classification=source.get("classification", 0), **content)["id"]
    return originals


def evaluate_retrieval(call, scope, questions, originals, documents, model, preview=False):
    aliases = {identifier: name for name, identifier in originals.items()}
    rows = []
    for question in questions:
        query = {"compartment": scope, "query": question["query"],
                 "retrieval_query": question["retrieval_query"], "model": model or MODEL}
        if model or preview:
            proposal = call("analyst-propose", **query)
            hits = proposal["sources"]
        else:
            hits = call("search", compartment=scope, query=question["retrieval_query"],
                        classification=0, limit=6)["hits"]
        candidates = {source["id"]: source for source in hits}
        invalid_excerpts = 0
        for source in hits:
            name = aliases.get(source["id"])
            if name is None:
                invalid_excerpts += 1
                continue
            definition = documents[name]
            original = documents[definition.get("same_bytes_as", name)]
            value = definition["title"] if source["field"] == "title" else original["body"]
            start = source["offset"]
            excerpt = source["excerpt"]
            reference = source.get("source", {})
            invalid_excerpts += (type(start) is not int or start < 0 or not 1 <= len(excerpt) <= 240
                                 or excerpt != value[start:start + len(excerpt)]
                                 or reference.get("record") != source["id"]
                                 or reference.get("original_sha256") !=
                                 hashlib.sha256(original["body"].encode()).hexdigest())
        observed_candidates = {aliases.get(identifier, "unknown") for identifier in candidates}
        expected = set(question["relevant"])
        row = {
            "id": question["id"],
            "candidates": sorted(observed_candidates),
            "candidate_order": [aliases.get(identifier, "unknown") for identifier in candidates],
            "candidate_set_matches": observed_candidates == set(question["candidates"]),
            "invalid_candidate_excerpts": invalid_excerpts,
            "retrieval": rates(score(expected, observed_candidates)),
        }
        if model or preview:
            payload = proposal["payload"]
            context = json.loads(json.loads(payload)["messages"][1]["content"])
            approved = [{"number": number, "title": hit["title"], "excerpt": hit["excerpt"]}
                        for number, hit in enumerate(hits, 1)]
            row["approved_context_matches"] = (
                context == {"query": question["query"], "sources": approved}
                and hashlib.sha256(payload.encode()).hexdigest() == proposal["sha256"]
            )
        if checks := question.get("evidence_excerpts"):
            excerpts = {aliases.get(identifier): source for identifier, source in candidates.items()}
            row["evidence_excerpts"] = {
                name: expected_text in excerpts.get(name, {}).get("excerpt", "") for name, expected_text in checks.items()
            }
            row["evidence_parts"] = {}
            for name, expected_part in question.get("evidence_parts", {}).items():
                hit = excerpts.get(name, {})
                reference = hit.get("source", {})
                record = call("inspect", compartment=scope, id=originals[name])
                part_spec = next(part for part in record["details"]["processing"]["segments"]
                                 if part["part"] == expected_part)
                row["evidence_parts"][name] = (reference.get("part") == expected_part
                    and reference["original_sha256"] == record["object"]["sha256"]
                    and reference["part_sha256"] == part_spec["sha256"]
                    and hit["offset"] == part_spec["start"] + reference["part_start"]
                    and hit["offset"] + len(hit["excerpt"]) == part_spec["start"] + reference["part_end"])
        if checks := question.get("excluded_excerpt_text"):
            excerpts = {aliases.get(identifier): source["excerpt"] for identifier, source in candidates.items()}
            row["excluded_excerpt_text"] = {
                name: name in excerpts and forbidden not in excerpts[name] for name, forbidden in checks.items()
            }
        if model:
            row["approved_payload_sha256"] = proposal["sha256"]
            if model == QUALIFICATION_MODEL:
                approved_request = json.loads(proposal["payload"])
                row["qualification_payload_matches"] = (
                    row["approved_context_matches"] and approved_request["model"] == QUALIFICATION_MODEL
                    and approved_request.get("think") is False and "tools" not in approved_request
                    and approved_request["messages"][0]["content"].endswith(
                        "Choose no sources when the exact fact is absent.")
                    and proposal["destination"] == "http://127.0.0.1:11435/api/chat"
                )
            started = time.monotonic()
            outcome = call(
                "analyst-approve", **query, entry="analyst-request", id=proposal["id"],
                destination=proposal["destination"], sha256=proposal["sha256"],
                public_query_confirmed=True, success=None,
            )
            row["approval_elapsed_seconds"] = round(time.monotonic() - started, 3)
            if not outcome["ok"]:
                row.update(model_error=outcome.get("code", "unknown_error"), selected=[],
                           selection=rates(score(expected, set())), invalid_citations=0, returned_citations=0,
                           expected_abstention=not expected, observed_abstention=False)
                rows.append(row)
                continue
            result = outcome["result"]
            observed = {aliases.get(source["id"], "unknown") for source in result["sources"]}
            invalid = sum(candidates.get(source["id"]) != source for source in result["sources"])
            row.update(selected=sorted(observed), selection=rates(score(expected, observed)),
                       invalid_citations=invalid, returned_citations=len(result["sources"]),
                       expected_abstention=not expected,
                       observed_abstention=result["status"] == "insufficient-evidence")
        rows.append(row)
    return rows


def measure_documents(call, definitions, originals, scope, other):
    counts = {"entities": [], "claims": []}
    documents = []
    for name, source in definitions.items():
        expected = definitions[source.get("same_bytes_as", name)]
        record = call("inspect", id=originals[name], include_examination=True,
                      compartment=other if source.get("different_compartment") else scope)
        digest = hashlib.sha256(expected["body"].encode()).hexdigest()
        documents.append({
            "id": name, "text_matches": record["body"] == expected["body"],
            "digest_matches": record["object"]["sha256"] == digest,
        })
        for kind in counts:
            terms = record["examination"]["extracted"][kind]
            observed = {(term["line"], term["text"]) for term in terms}
            annotated = {tuple(term) for term in expected[kind]}
            counts[kind].append({"id": name, **score(annotated, observed)})
    return documents, {
        kind: {"overall": rates({key: sum(row[key] for row in rows)
                                for key in ("true_positive", "false_positive", "false_negative")}),
               "documents": rows}
        for kind, rows in counts.items()
    }


def evaluate_records(call, originals, scope, other):
    def record(kind, title, **fields):
        return call("record-add", compartment=scope, classification=0, kind=kind, title=title, **fields)

    east = record("entity", "Morgan Hale", refs=[originals["east"]])["id"]
    west = record("entity", "Morgan Hale", refs=[originals["west"]])["id"]
    instrument = record("entity", "East Instrument", refs=[originals["east"]])["id"]
    edge_details = {"from": east, "to": instrument, "relation": "operates"}
    edge = record("relationship", "East operator", refs=[east, instrument, originals["east"]],
                  details=edge_details)["id"]
    graph = call("graph", compartment=scope)
    twins = {item["id"] for item in graph["nodes"] if item["title"] == "Morgan Hale"}
    details_restored = {item["id"]: item["details"] for item in graph["edges"]}

    call("record-add", compartment=scope, kind="event", title="Ambiguous slip",
         details={"date": "03/04/26"}, success=False)
    record("event", "Index opened", details={"date": "2026-03-01"})
    dated = record("event", "Receipt indexed", refs=[originals["date"]],
                   details={"date": "2026-03-05"})["id"]
    events = call("timeline", compartment=scope)["events"]

    repeated = {"support": [originals["east"], originals["relay"]]}
    conflict = record("claim", "Proposed common calibration value",
                      details={**repeated, "contradiction": [originals["west"]]})
    supported = record("claim", "East calibration was recorded", details=repeated)
    hypothesis = record("hypothesis", "The instruments may have used a common calibration",
                        details={**repeated, "contradiction": [originals["west"]], "confidence": "low"})
    unsupported = record("claim", "The original receipt was signed by a technician")
    gap = record("gap", "Acquire the original signed receipt", refs=[originals["date"]])
    proof = [call("claim-assess", compartment=scope, id=item["id"])
             for item in (conflict, supported, hypothesis, unsupported)]
    conflict_proof, supported_proof, hypothesis_proof, unsupported_proof = proof

    call("record-add", compartment=scope, kind="finding", title=unsupported["title"], success=False)
    finding = record("finding", "The receipt index records a date", refs=[originals["date"]])
    propagated = record("note", "Restricted attachment annotation", refs=[originals["restricted"]])
    call("inspect", compartment=scope, id=originals["other"], success=False)
    call("record-add", compartment=scope, kind="note", title="Cross-compartment citation",
         refs=[originals["other"]], success=False)
    call("inspect", compartment=other, id=originals["east"], success=False)

    dossier = call("report-create", compartment=scope, classification=0, type="daily")
    report = call("inspect", compartment=scope, id=dossier["id"])
    content = report["details"]["report"]
    assessments = {item["id"]: item for item in content["assessment"]["assessments"]}
    retrieved = {item["id"] for item in content["sources"]}
    sources = {
        originals["east"], originals["relay"], originals["west"], originals["date"],
        originals["injection"], originals["restricted"],
        conflict["id"], supported["id"], hypothesis["id"], unsupported["id"], gap["id"], finding["id"],
    }
    headings = {"Scope and period", "Relevant sources", "Significant findings",
                "Supporting evidence and confidence", "Contradictions and unresolved questions",
                "Recommendation", "Generation"}
    reported_findings = content["assessment"]["findings"]
    unsupported_findings = sum(title != finding["title"] for title in reported_findings)
    integrity = call("report-create", compartment=scope, type="evidence")
    integrity_report = call("inspect", compartment=scope, id=integrity["id"])["details"]["report"]
    verified = {item["id"]: item["sha256"] for item in integrity_report["integrity"]["verified_originals"]}
    expected_digests = {
        identifier: call("inspect", compartment=scope, id=identifier)["object"]["sha256"]
        for name, identifier in originals.items() if name not in {"other", "plain"}
    }

    return {
        "curated_entity_disambiguation": twins == {east, west}
        and call("inspect", compartment=scope, id=east)["refs"] == [originals["east"]]
        and call("inspect", compartment=scope, id=west)["refs"] == [originals["west"]],
        "curated_relationship_accuracy": details_restored == {edge: edge_details},
        "timeline_accuracy": [item["date"] for item in events] == ["2026-03-01", "2026-03-05"]
        and events[1]["id"] == dated and events[1]["refs"] == [originals["date"]],
        "duplicate_source_detection": list(supported_proof["support_groups"].values())
        == [[originals["east"], originals["relay"]]],
        "corroboration_accuracy": supported_proof["status"] == "support-reported"
        and supported_proof["independence"] == "unverified",
        "contradiction_detection": conflict_proof["status"] == "conflicting-evidence"
        and list(conflict_proof["contradiction_groups"].values()) == [[originals["west"]]],
        "hypothesis_grounding": hypothesis_proof["status"] == "conflicting-evidence"
        and assessments[hypothesis["id"]]["confidence"] == "low",
        "curated_information_gap": content["assessment"]["gaps"] == [gap["title"]]
        and gap["title"] in report["body"],
        "derived_evidence_gaps": assessments[unsupported["id"]]["status"] == "insufficient-evidence"
        and assessments[conflict["id"]]["status"] == "conflicting-evidence"
        and assessments[supported["id"]]["status"] == "support-reported"
        and f"[{unsupported['id']}] No supporting or contradicting originals are linked." in report["body"]
        and f"[{conflict['id']}] Supporting and contradicting originals are linked." in report["body"],
        "report_completeness": retrieved == sources
        and headings <= {line[3:] for line in report["body"].splitlines() if line.startswith("## ")},
        "unsupported_claim_labeled": unsupported_proof["status"] == "insufficient-evidence"
        and assessments[unsupported["id"]]["supporting"] == 0
        and reported_findings == [finding["title"]],
        "classification_propagation": propagated["classification"] == dossier["classification"] == 3,
        "compartment_isolation": originals["other"] not in retrieved,
        "evidence_traceability": retrieved <= set(report["refs"]) and verified == expected_digests,
        "unsupported_finding_frequency": {"unsupported": unsupported_findings, "total": len(reported_findings)},
    }


def model_passed(rows):
    return all(not row.get("model_error") and row["candidate_set_matches"] and row["invalid_candidate_excerpts"] == 0
               and row["invalid_citations"] == 0 and row["selection"]["false_positive"] == 0
               and row["selection"]["false_negative"] == 0
               and row["expected_abstention"] == row["observed_abstention"] for row in rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=(*MODELS, QUALIFICATION_MODEL),
                        help="score selection through approval with a local-only Ollama")
    parser.add_argument("--dataset", choices=DATASETS, default="north-pier")
    parser.add_argument("--compare-with", type=Path, metavar="CITADEL",
                        help="also run a baseline checkout's launcher on the same disposable vault")
    args = parser.parse_args()
    if args.model == QUALIFICATION_MODEL and os.environ.get("CITADEL_ANALYST_QUALIFY_4B") != "1":
        parser.error("the 4B qualification requires CITADEL_ANALYST_QUALIFY_4B=1")
    if args.compare_with and not args.model:
        parser.error("--compare-with requires --model")
    data = json.loads(DATASETS[args.dataset].read_text(encoding="utf-8"))
    harness = CitadelTests()
    try:
        harness.setUp()
        scope = harness.call("compartment-create", name="Synthetic evaluation sources", classification=0)["id"]
        originals = load_documents(harness.call, data["documents"], scope, harness.other)
        preview = args.dataset not in ("north-pier", "holdout")
        if args.model or preview:
            harness.call("compartment-policy", compartment=scope, model_enabled=True)
        questions = evaluate_retrieval(
            harness.call, scope, data["questions"], originals, data["documents"], args.model, preview)
        result = {"dataset": data["name"], "lane": "local-model" if args.model else "deterministic",
                  "questions": questions}
        passed = all(row["candidate_set_matches"] and row["invalid_candidate_excerpts"] == 0
                     and row.get("approved_context_matches", True)
                     and row.get("qualification_payload_matches", True)
                     for row in questions)
        passed &= all(all(row.get(key, {}).values()) for row in questions
                      for key in ("evidence_excerpts", "evidence_parts", "excluded_excerpt_text"))
        if args.model:
            result["model"] = args.model
            passed &= model_passed(questions)
            if args.compare_with:
                baseline = evaluate_retrieval(
                    partial(harness.call, executable=args.compare_with.resolve()),
                    scope, data["questions"], originals, data["documents"], args.model)
                orders_match = all(left["candidate_order"] == right["candidate_order"]
                                   for left, right in zip(questions, baseline))
                result["comparison"] = {"baseline_passed": model_passed(baseline),
                                        "candidate_orders_match": orders_match, "questions": baseline}
                passed &= orders_match
        elif args.dataset == "north-pier":
            documents, extraction = measure_documents(
                harness.call, data["documents"], originals, scope, harness.other)
            records = evaluate_records(harness.call, originals, scope, harness.other)
            result.update(document_extraction=documents, candidate_extraction=extraction, records=records)
            passed &= all(row["text_matches"] and row["digest_matches"] for row in documents)
            passed &= all(row["false_positive"] == row["false_negative"] == 0
                          for row in extraction["entities"]["documents"])
            passed &= all(row["false_positive"] == 0
                          and (row["false_negative"] == 0 or
                               (row["id"] == "plain" and row["true_positive"] >= 1))
                          for row in extraction["claims"]["documents"])
            passed &= all(value for value in records.values() if isinstance(value, bool))
    finally:
        harness.doCleanups()
    result["passed"] = passed
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
