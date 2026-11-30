"""Single-host development benchmark with synthetic data and isolated credentials."""
import json
import os
import platform
from pathlib import Path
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
    process = subprocess.run(command, input=body, text=True, check=True, capture_output=True,
                             env={**os.environ, "CITADEL_HOME": str(home)})
    elapsed = perf_counter() - start
    return elapsed, json.loads(process.stdout).get("result")


def measure(home, size_mib=8):
    samples = {}
    samples["startup_ms"] = median(invoke(home)[0] for _ in range(5)) * 1000
    samples["vault_create_seconds"], vault = invoke(home, "vault-create", name="Synthetic benchmark")
    scope = {"vault": vault["vault"]}
    samples["unlock_ms"] = median(invoke(home, "vault-info", **scope)[0] for _ in range(5)) * 1000
    _, lab = invoke(home, "compartment-create", name="Synthetic", **scope)
    query_scope = {**scope, "compartment": lab["id"]}
    invoke(home, "import-text", title="Search fixture", source="Experimental calibration measured 42.", **query_scope)
    source = home.parent / "sample.bin"
    with source.open("wb") as target:
        block = bytes(range(256)) * 4096
        for _ in range(size_mib):
            target.write(block)
    duration, _ = invoke(home, "import-file", title="Binary fixture", source=str(source), **query_scope)
    samples["binary_import_mib_per_second"] = size_mib / duration
    samples["search_ms"] = median(invoke(home, "search", query="calibration", **query_scope)[0] for _ in range(5)) * 1000
    samples["verify_seconds"] = invoke(home, "verify", **scope)[0]
    target = home.parent / "backup"
    target.mkdir(mode=0o700)
    samples["backup_seconds"] = invoke(home, "backup-create", destination=str(target), **scope)[0]
    samples["restore_seconds"] = invoke(home.parent / "restored", "backup-restore", source=str(target), **scope)[0]
    return {"host": platform.machine(), "platform": platform.mac_ver()[0], "binary_fixture_mib": size_mib,
            "samples": {name: round(value, 3) for name, value in samples.items()}}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="citadel-bench-") as directory:
        print(json.dumps(measure(Path(directory) / "vaults"), indent=2))
