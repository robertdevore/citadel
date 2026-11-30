"""Single-host development benchmark with synthetic data and isolated credentials."""
import argparse
import hashlib
import json
import math
import os
import platform
from pathlib import Path
import resource
import shutil
from statistics import median
import subprocess
import tempfile
from time import perf_counter

REPO = Path(__file__).resolve().parents[1]
PASSWORD = "fictional benchmark passphrase"


def invoke(home, operation=None, **options):
    command = [REPO / "citadel"]
    body = ""
    if operation:
        command.append("request")
        body = json.dumps({"operation": operation, "passphrase": PASSWORD, **options}) + "\n"
    else:
        command.append("doctor")
    start = perf_counter()
    process = subprocess.run(command, input=body, text=True, check=True, capture_output=True, timeout=90,
                             env={**os.environ, "CITADEL_HOME": str(home)})
    elapsed = perf_counter() - start
    return elapsed, json.loads(process.stdout).get("result")


def millisecond_series(values):
    ordered = sorted(values)
    return {
        "iterations": len(ordered),
        "p50_ms": round(median(ordered) * 1000, 3),
        "p95_ms": round(ordered[math.ceil(len(ordered) * 0.95) - 1] * 1000, 3),
        "max_ms": round(ordered[-1] * 1000, 3),
    }


def write_fixture(source, size_mib):
    with source.open("wb") as target:
        block = bytes(range(256)) * 4096
        for _ in range(size_mib):
            target.write(block)


def measure_native_stream(directory, size_mib, repetitions):
    source = directory / "synthetic-stream.bin"
    output = directory / "sealed-stream"
    write_fixture(source, size_mib)
    runtime = shutil.which("kujo")
    if not runtime or subprocess.check_output([runtime, "--version"], text=True, timeout=5).strip() != "kujo 1.10.0":
        raise RuntimeError("Kujo 1.10.0 is required")
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    expected = digest.hexdigest()
    seal, verify = [], []
    for _ in range(repetitions):
        try:
            command = [REPO / ".build/citadel-host", Path(runtime).resolve(), "run",
                       "--untrusted", "--allow-clock", "--allow-random", REPO / "scripts/encryption-benchmark.kujo",
                       "--", source, output, str(size_mib * (1 << 20))]
            result = json.loads(subprocess.check_output(command, text=True, timeout=60, cwd=REPO))
            if result["sha256"] != expected:
                raise RuntimeError("native ciphertext verification disagreed with the source digest")
            seal.append(result["seal_ms"] / 1000)
            verify.append(result["verify_ms"] / 1000)
        finally:
            output.unlink(missing_ok=True)
    return {"binary_fixture_mib": size_mib, "seal": millisecond_series(seal), "verify": millisecond_series(verify),
            "median_seal_mib_per_second": round(size_mib / median(seal), 3),
            "median_verify_mib_per_second": round(size_mib / median(verify), 3)}


def measure(home, size_mib=8, documents=16, repetitions=5, soak_rounds=12):
    samples = {}
    started = perf_counter()
    resources_before = resource.getrusage(resource.RUSAGE_CHILDREN)
    startup = millisecond_series([invoke(home)[0] for _ in range(repetitions)])
    samples["startup_ms"] = startup["p50_ms"]
    samples["vault_create_seconds"], vault = invoke(home, "vault-create", name="Synthetic benchmark")
    scope = {"vault": vault["vault"]}
    unlock = millisecond_series([invoke(home, "vault-info", **scope)[0] for _ in range(repetitions)])
    samples["unlock_ms"] = unlock["p50_ms"]
    _, lab = invoke(home, "compartment-create", name="Synthetic", **scope)
    query_scope = {**scope, "compartment": lab["id"]}
    imports = []
    for number in range(documents):
        elapsed, _ = invoke(home, "import-text", title=f"Search fixture {number}",
                            source=f"Experimental calibration measured {42 + number}.", **query_scope)
        imports.append(elapsed)
    samples["incremental_text_import_records_per_second"] = documents / sum(imports)
    samples["index_rebuild_seconds"], _ = invoke(home, "index-rebuild", confirmed=True, **query_scope)
    samples["index_rebuild_text_records_per_second"] = documents / samples["index_rebuild_seconds"]
    source = home.parent / "sample.bin"
    write_fixture(source, size_mib)
    duration, _ = invoke(home, "import-file", title="Binary fixture", source=str(source), **query_scope)
    samples["binary_import_mib_per_second"] = size_mib / duration
    searches = millisecond_series([invoke(home, "search", query="calibration", **query_scope)[0]
                                  for _ in range(repetitions)])
    samples["search_ms"] = searches["p50_ms"]
    samples["verify_seconds"] = invoke(home, "verify", **scope)[0]
    target = home.parent / "backup"
    target.mkdir(mode=0o700)
    samples["backup_seconds"] = invoke(home, "backup-create", destination=str(target), **scope)[0]
    restored = home.parent / "restored"
    samples["restore_seconds"] = invoke(restored, "backup-restore", source=str(target), **scope)[0]
    samples["backup_binary_mib_per_second"] = size_mib / samples["backup_seconds"]
    samples["restore_binary_mib_per_second"] = size_mib / samples["restore_seconds"]

    repeat_search = []
    soak_started = perf_counter()
    for number in range(soak_rounds):
        elapsed, result = invoke(restored, "search", query="calibration", **query_scope)
        if len(result["hits"]) == 0:
            raise RuntimeError("restored benchmark corpus returned no evidence")
        repeat_search.append(elapsed)
        if number % 4 == 0:
            _, verified = invoke(restored, "verify", **scope)
            if verified["objects_verified"] != documents + 1:
                raise RuntimeError("restored benchmark corpus failed integrity verification")

    soak_seconds = perf_counter() - soak_started
    wall = perf_counter() - started
    resources = resource.getrusage(resource.RUSAGE_CHILDREN)
    user_seconds = resources.ru_utime - resources_before.ru_utime
    system_seconds = resources.ru_stime - resources_before.ru_stime
    rss_bytes = resources.ru_maxrss if platform.system() == "Darwin" else resources.ru_maxrss * 1024
    return {
        "host": platform.machine(), "platform": platform.mac_ver()[0], "binary_fixture_mib": size_mib,
        "text_records": documents,
        "samples": {name: round(value, 3) for name, value in samples.items()},
        "latency": {"startup": startup, "unlock": unlock, "search": searches},
        "repeated_restore_reads": {**millisecond_series(repeat_search), "duration_seconds": round(soak_seconds, 3),
                                   "integrity_checks": (soak_rounds + 3) // 4},
        "resources": {"wall_seconds": round(wall, 3), "child_user_seconds": round(user_seconds, 3),
                      "child_system_seconds": round(system_seconds, 3), "child_peak_rss_mib": round(rss_bytes / 2**20, 3),
                      "aggregate_child_cpu_percent_of_one_core": round((user_seconds + system_seconds) / wall * 100, 3)},
    }


def bounded_integer(minimum, maximum):
    def parse(value):
        number = int(value)
        if number < minimum or number > maximum:
            raise argparse.ArgumentTypeError(f"expected {minimum} through {maximum}")
        return number
    return parse


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary-mib", type=bounded_integer(1, 128), default=8)
    parser.add_argument("--documents", type=bounded_integer(1, 128), default=16)
    parser.add_argument("--repetitions", type=bounded_integer(3, 30), default=5)
    parser.add_argument("--soak-rounds", type=bounded_integer(1, 120), default=12)
    parser.add_argument("--native-stream-only", action="store_true", help="measure adapter encryption and verify")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="citadel-bench-") as directory:
        root = Path(directory)
        if args.native_stream_only:
            result = measure_native_stream(root, args.binary_mib, args.repetitions)
        else:
            result = measure(root / "vaults", args.binary_mib, args.documents, args.repetitions, args.soak_rounds)
        print(json.dumps(result, indent=2))
