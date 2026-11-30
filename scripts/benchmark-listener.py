#!/usr/bin/env python3
"""Measure one Citadel loopback listener with disposable synthetic data."""
import argparse
from contextlib import closing
import http.client
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import tempfile
import time

from benchmark import millisecond_series

REPO = Path(__file__).resolve().parents[1]


def resident_mib(pid):
    children = subprocess.run(["/usr/bin/pgrep", "-P", str(pid)], capture_output=True, text=True, timeout=5)
    pids = ",".join([str(pid), *children.stdout.split()])
    result = subprocess.check_output(["/bin/ps", "-o", "rss=", "-p", pids], text=True, timeout=5)
    return sum(int(value) for value in result.split()) / 1024


def benchmark(root, seconds):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = subprocess.Popen([REPO / "citadel", "--json", "start", str(port)], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env={**os.environ, "CITADEL_HOME": str(root)})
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

        def request(operation, **options):
            data = json.dumps({"operation": operation, **credentials, **options})
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            started = time.monotonic()
            with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=5)) as connection:
                connection.request("POST", "/api/v1/operations", data, headers)
                response = connection.getresponse()
                reply = json.loads(response.read())
            if response.status != 200 or not reply["ok"]:
                raise RuntimeError(f"listener operation {operation} failed with HTTP {response.status}")
            return time.monotonic() - started, reply["result"]

        credentials["vault"] = request("vault-create", name="Synthetic listener benchmark")[1]["vault"]
        credentials["compartment"] = request("compartment-create", name="Synthetic measurements", classification=0)[1]["id"]
        original = request("import-text", title="Synthetic calibration", source="A lamp calibration measured 42 units.")[1]["id"]
        request("record-add", kind="note", title="Measurement reference", refs=[original])
        initial_rss = resident_mib(server.pid)
        rss = [initial_rss]
        search, graph, health = [], [], []
        integrity_checks = 0
        started = time.monotonic()
        while time.monotonic() - started < seconds:
            elapsed, result = request("search", query="calibration")
            if original not in [item["id"] for item in result["hits"]]:
                raise RuntimeError("listener search lost the expected source")
            search.append(elapsed)
            elapsed, result = request("visualization", dataset="lineage", limit=24)
            if not result["edges"] or result["edges"][0]["to"] != original:
                raise RuntimeError("listener graph lost the expected source")
            graph.append(elapsed)
            elapsed, result = request("protection-status")
            if result["offline"]:
                raise RuntimeError("listener protection state changed")
            health.append(elapsed)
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
    parser.add_argument("--seconds", type=int, default=600)
    args = parser.parse_args()
    if not 10 <= args.seconds <= 3600:
        parser.error("--seconds must be between 10 and 3600")
    with tempfile.TemporaryDirectory(prefix="citadel-listener-benchmark-") as workspace:
        print(json.dumps(benchmark(Path(workspace), args.seconds), indent=2))
