#!/usr/bin/env python3
"""Measure one Citadel loopback listener with disposable synthetic data."""
import argparse
import base64
from collections import Counter, defaultdict
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from contextlib import closing
import http.client
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import tempfile
from threading import Event
import time
from typing import NamedTuple, Optional

from benchmark import bounded_integer, millisecond_series

REPO = Path(__file__).resolve().parents[1]


class RequestTiming(NamedTuple):
    total: float
    successful_attempt: float
    prior_attempts_and_backoff: float
    admission_lock: Optional[float] = None
    operation_execution: Optional[float] = None
    envelope_read: Optional[float] = None
    credential_derivation: Optional[float] = None
    catalog_open: Optional[float] = None
    remaining_execution: Optional[float] = None


def resident_mib(pid):
    children = subprocess.run(["/usr/bin/pgrep", "-P", str(pid)], capture_output=True, text=True, timeout=5)
    pids = ",".join([str(pid), *children.stdout.split()])
    result = subprocess.check_output(["/bin/ps", "-o", "rss=", "-p", pids], text=True, timeout=5)
    return sum(int(value) for value in result.split()) / 1024


def concurrent_benchmark(root, request, credentials, original, pid, seconds, clients, documents, write_interval, profile):
    corpus_started = time.monotonic()
    for offset in range(1, documents, 16):
        files = []
        for n in range(offset, min(offset + 16, documents)):
            text = (f"Fictional calibration station {n}. Gauge {n % 17} registered {10 + n % 73} units. "
                    "The laboratory copied the field note into the local evidence register. ") * 6
            files.append({"filename": f"measurement-{n}.txt", "source": base64.b64encode(text.encode()).decode()})
        request("import-selected-files", files=files, retry=Counter())
    other = request("compartment-create", name="Separate synthetic scope", classification=3, retry=Counter())[1]["id"]
    decoy = request("import-text", compartment=other, title="Classified fixture",
                    source="Calibration station and reference calibration.", retry=Counter())[1]["id"]
    catalogue_seconds = time.monotonic() - corpus_started
    rss = [resident_mib(pid)]
    completed = Event()
    started = time.monotonic()
    deadline = started + seconds

    def reader(lane):
        samples = defaultdict(list)
        retries = Counter()
        cycles = 0
        if completed.wait(lane * 0.09):
            return samples, retries
        while time.monotonic() < deadline and not completed.is_set():
            if cycles % 2 == 0:
                elapsed, result = request("search", query="reference calibration", limit=8, retry=retries)
                if {hit["id"] for hit in result["hits"]} != {original}:
                    raise RuntimeError("scoped search returned an incorrect original")
                samples["search_exact"].append(elapsed)
            else:
                elapsed, result = request("search", mode="full-text", query="calibration station", limit=8, retry=retries)
                if result["total"] != documents or any(hit["id"] == decoy for hit in result["hits"]):
                    raise RuntimeError("broad scoped search returned an unexpected corpus")
                samples["search_full_text"].append(elapsed)
            elapsed, graph = request("visualization", dataset="lineage", limit=24, retry=retries)
            if not any(edge["to"] == original for edge in graph["edges"]):
                raise RuntimeError("lineage lost its expected source")
            samples["graph"].append(elapsed)
            elapsed, protection = request("protection-status", retry=retries)
            if protection["offline"]:
                raise RuntimeError("protection state changed in the benchmark vault")
            samples["protection_status"].append(elapsed)
            cycles += 1
            if cycles % 10 == 0:
                elapsed, evidence = request("evidence-verify", id=original, retry=retries)
                if not evidence["verified"]:
                    raise RuntimeError("evidence integrity failed during the run")
                samples["evidence_verify"].append(elapsed)
            completed.wait(max(0, min(1, deadline - time.monotonic())))
        return samples, retries

    def writer():
        samples = defaultdict(list)
        retries = Counter()
        next_write = started + write_interval
        while next_write < deadline:
            if completed.wait(max(0, next_write - time.monotonic())) or time.monotonic() >= deadline:
                break
            marker = f"synthetic checkpoint {len(samples['import_text']):05d}"
            elapsed, written = request("import-text", title="Mixed workload original", source=marker, retry=retries)
            samples["import_text"].append(elapsed)
            elapsed, result = request("search", query=marker, retry=retries)
            if {hit["id"] for hit in result["hits"]} != {written["id"]}:
                raise RuntimeError("new evidence was missing from read-after-write search")
            samples["read_after_write"].append(elapsed)
            next_write = max(next_write + write_interval, time.monotonic() + write_interval)
        return samples, retries

    totals = defaultdict(list)
    retry_counts = Counter()
    with ThreadPoolExecutor(max_workers=clients + bool(write_interval)) as executor:
        tasks = [executor.submit(reader, lane) for lane in range(clients)]
        if write_interval:
            tasks.append(executor.submit(writer))
        try:
            remaining = tasks
            while remaining:
                finished, remaining = wait(remaining, timeout=10, return_when=FIRST_EXCEPTION)
                rss.append(resident_mib(pid))
                for task in finished:
                    samples, retries = task.result()
                    for operation, values in samples.items():
                        totals[operation].extend(values)
                    retry_counts.update(retries)
        finally:
            completed.set()
    elapsed = time.monotonic() - started
    writes = len(totals.get("import_text", []))
    expected = documents + 1 + writes
    report = subprocess.run([REPO / "citadel", "request"], input=json.dumps({
        "operation": "verify", "vault": credentials["vault"], "passphrase": credentials["passphrase"],
    }) + "\n", env={**os.environ, "CITADEL_HOME": str(root)}, capture_output=True, text=True,
        timeout=120, check=True)
    verified = json.loads(report.stdout)["result"]
    if verified["objects_verified"] != expected or verified["unreferenced_ciphertext"]:
        raise RuntimeError("final evidence and ledger verification did not match the workload")
    def timing_series(field):
        series = {}
        for name, timings in sorted(totals.items()):
            values = [value for timing in timings if (value := getattr(timing, field)) is not None]
            if values:
                series[name] = millisecond_series(values)
        return series

    output = {
        "target_seconds": seconds, "elapsed_seconds": round(elapsed, 3),
        "workload": {"readers": clients, "corpus_documents": documents, "separate_scope_documents": 1,
                     "write_interval_seconds": write_interval, "corpus_setup_seconds": round(catalogue_seconds, 3)},
        "latency": timing_series("total"),
        "successful_attempt_latency": timing_series("successful_attempt"),
        "prior_attempts_and_backoff_latency": timing_series("prior_attempts_and_backoff"),
        "retry_policy": "Retry-After plus up to 99 ms of jitter, with a 10 second retry window",
        "retry_counts": dict(sorted(retry_counts.items())),
        "successful_operations_per_second": round(sum(len(items) for items in totals.values()) / elapsed, 3),
        "listener_tree_rss_mib": {"first": round(rss[0], 3), "peak": round(max(rss), 3),
                                  "end": round(rss[-1], 3), "samples": len(rss)},
        "final_objects_verified": verified["objects_verified"], "final_ledger_entries_verified": verified["ledger"]["entries"],
        "writes_verified": writes,
    }
    if profile:
        output["admission_lock_latency"] = timing_series("admission_lock")
        output["operation_execution_latency"] = timing_series("operation_execution")
        output["protected_execution_breakdown"] = {
            field: timing_series(field)
            for field in ("envelope_read", "credential_derivation", "catalog_open", "remaining_execution")
        }
        if any(series.keys() != output["operation_execution_latency"].keys()
               for series in output["protected_execution_breakdown"].values()):
            raise RuntimeError("missing protected execution timings")
    return output


def benchmark(root, seconds, clients=1, documents=1, write_interval=0, profile=False):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = subprocess.Popen([REPO / "citadel", "--json", "start", str(port)], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env={**os.environ, "CITADEL_HOME": str(root),
                                   "CITADEL_BENCHMARK_TIMING": "1" if profile else "0"})
    try:
        ready, _, _ = select.select([server.stdout], [], [], 15)
        if not ready:
            raise RuntimeError("listener did not announce readiness")
        envelope = json.loads(server.stdout.readline())
        url = envelope["result"]["url"]
        token = url.split("#", 1)[1]
        for attempt in range(30):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except OSError:
                if attempt == 29:
                    raise
                time.sleep(0.1)
        credentials = {"passphrase": "fictional resource benchmark passphrase"}

        def request(operation, retry=None, **options):
            data = json.dumps({"operation": operation, **credentials, **options})
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            started = time.monotonic()
            while True:
                attempt_started = time.monotonic()
                with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=15 if retry is not None else 5)) as connection:
                    connection.request("POST", "/api/v1/operations", data, headers)
                    response = connection.getresponse()
                    retry_after = response.getheader("Retry-After")
                    server_timing = response.getheader("X-Citadel-Benchmark-Timing")
                    vault_timing = response.getheader("X-Citadel-Benchmark-Vault")
                    reply = json.loads(response.read())
                if response.status == 200 and reply["ok"]:
                    finished = time.monotonic()
                    admission, execution = None, None
                    if profile and operation != "protection-status":
                        fields = (server_timing or "").split(",")
                        if len(fields) != 2 or not all(value.isascii() and value.isdecimal() for value in fields):
                            raise RuntimeError(f"listener operation {operation} returned invalid benchmark timing")
                        admission, execution = [int(value) / 1000 for value in fields]
                    phases = ()
                    if profile and vault_timing is not None:
                        fields = vault_timing.split(",")
                        if len(fields) != 4 or not all(value.isascii() and value.isdecimal() for value in fields):
                            raise RuntimeError(f"listener operation {operation} returned invalid vault timing")
                        phases = tuple(int(value) / 1000 for value in fields)
                        if execution is None or not -0.001 <= execution - sum(phases) <= 0.004:
                            raise RuntimeError(f"listener operation {operation} returned inconsistent vault timing")
                    return RequestTiming(finished - started, finished - attempt_started,
                                         attempt_started - started, admission, execution, *phases), reply["result"]
                code = reply.get("code")
                if retry is None or response.status != 429 or code not in ("busy", "rate_limited"):
                    raise RuntimeError(f"listener operation {operation} failed with HTTP {response.status} ({code})")
                retry[code] += 1
                if retry_after is None or not retry_after.isascii() or not retry_after.isdecimal():
                    raise RuntimeError(f"listener operation {operation} returned an invalid Retry-After header")
                delay = int(retry_after) + (time.monotonic_ns() % 100) / 1000
                if time.monotonic() + delay >= started + 10:
                    raise RuntimeError(f"listener operation {operation} exhausted its retry budget ({code})")
                time.sleep(delay)

        concurrent = profile or clients > 1 or documents > 1 or write_interval > 0
        credentials["vault"] = request("vault-create", name="Synthetic listener benchmark")[1]["vault"]
        credentials["compartment"] = request("compartment-create", name="Synthetic measurements", classification=0)[1]["id"]
        source = "A reference calibration station measured 42 units." if concurrent else "A lamp calibration measured 42 units."
        original = request("import-text", title="Synthetic calibration", source=source)[1]["id"]
        request("record-add", kind="note", title="Measurement reference", refs=[original])
        if concurrent:
            return concurrent_benchmark(root, request, credentials, original, server.pid,
                                        seconds, clients, documents, write_interval, profile)
        initial_rss = resident_mib(server.pid)
        rss = [initial_rss]
        search, graph, health = [], [], []
        integrity_checks = 0
        started = time.monotonic()
        while time.monotonic() - started < seconds:
            elapsed, result = request("search", query="calibration")
            if original not in [item["id"] for item in result["hits"]]:
                raise RuntimeError("listener search lost the expected source")
            search.append(elapsed.total)
            elapsed, result = request("visualization", dataset="lineage", limit=24)
            if not result["edges"] or result["edges"][0]["to"] != original:
                raise RuntimeError("listener graph lost the expected source")
            graph.append(elapsed.total)
            elapsed, result = request("protection-status")
            if result["offline"]:
                raise RuntimeError("listener protection state changed")
            health.append(elapsed.total)
            if len(search) % 10 == 0:
                _, result = request("evidence-verify", id=original)
                if not result["verified"]:
                    raise RuntimeError("listener evidence integrity was lost")
                integrity_checks += 1
                rss.append(resident_mib(server.pid))
            time.sleep(1)
        rss.append(resident_mib(server.pid))
        return {
            "target_seconds": seconds, "elapsed_seconds": round(time.monotonic() - started, 3),
            "search": millisecond_series(search), "graph": millisecond_series(graph),
            "protection_status": millisecond_series(health), "evidence_checks": integrity_checks,
            "listener_tree_rss_mib": {"first": round(rss[0], 3), "peak": round(max(rss), 3), "end": round(rss[-1], 3)},
        }
    finally:
        server.terminate()
        try:
            server.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.communicate(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=bounded_integer(10, 3600), default=600)
    parser.add_argument("--clients", type=bounded_integer(1, 16), default=1)
    parser.add_argument("--documents", type=bounded_integer(1, 768), default=1)
    parser.add_argument("--write-interval", type=bounded_integer(0, 300), default=0)
    parser.add_argument("--server-timing", action="store_true", help="collect gate wait and operation time from the synthetic listener")
    args = parser.parse_args()
    if args.write_interval and not 5 <= args.write_interval < args.seconds:
        parser.error("--write-interval must be zero or at least five seconds and shorter than --seconds")
    with tempfile.TemporaryDirectory(prefix="citadel-listener-benchmark-") as workspace:
        result = benchmark(Path(workspace), args.seconds, args.clients, args.documents, args.write_interval,
                           args.server_timing)
        print(json.dumps(result, indent=2))
