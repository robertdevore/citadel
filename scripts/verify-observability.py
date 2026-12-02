#!/usr/bin/env python3
"""Verify optional Watchdog and Lens integrations against disposable synthetic services."""
import argparse
from contextlib import closing, contextmanager
import http.client
import json
import os
from pathlib import Path
import secrets
import select
import socket
import subprocess
import tempfile
import time

from benchmark import PASSWORD, REPO, invoke


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@contextmanager
def launch(command, cwd, environment):
    process = subprocess.Popen(command, cwd=cwd, env=environment, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        yield process
    finally:
        process.terminate()
        try:
            process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate(timeout=5)


def request(port, method, target, token=None, batch=None):
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=5)) as connection:
        connection.request(method, target, json.dumps(batch) if batch is not None else None, headers)
        response = connection.getresponse()
        return response.status, response.read()


def readiness(process, port, target):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline and process.poll() is None:
        try:
            if request(port, "GET", target)[0] == 200:
                return
        except OSError:
            pass
        time.sleep(0.1)
    raise RuntimeError(f"fixture listener did not become ready at {target}")


def fixture(home):
    _, vault = invoke(home, "vault-create", name="Synthetic verification fixture")
    access = {"vault": vault["vault"]}
    _, scope = invoke(home, "compartment-create", **access, name="Synthetic workspace", classification=0)
    access["compartment"] = scope["id"]
    _, evidence = invoke(home, "import-text", **access, title="Synthetic verification evidence",
                         source="Synthetic confidential diagnostic fixture canary")
    invoke(home, "record-add", **access, kind="note", title="Synthetic evidence reference", refs=[evidence["id"]])
    invoke(home, "diagnostics-check", **access, confirmed=True)
    return access


def verify_watchdog(root, home, scope, checkout):
    _, batch = invoke(home, "diagnostics-watchdog", **scope, confirmed=True)
    serialized = json.dumps(batch)
    for sensitive in [*scope.values(), PASSWORD, str(home), "Synthetic confidential diagnostic fixture canary"]:
        assert sensitive not in serialized
    port = free_port()
    token = secrets.token_urlsafe(32)
    proxy_token = secrets.token_urlsafe(32)
    exporters = root / "exporters.json"
    exporters.write_text(json.dumps({"schema_version": "watchdog.exporters.v1", "exporters": []}))
    environment = {
        **{key: os.environ[key] for key in ("PATH", "HOME", "TMPDIR") if key in os.environ},
        "WDG_HOST": "127.0.0.1", "WDG_PORT": str(port), "WDG_DB_PATH": str(root / "watchdog.db"),
        "WDG_API_AUTH_MODE": "token", "WDG_API_AUTH_TOKEN": token,
        "WDG_PROXY_AUTHZ_MODE": "token", "WDG_PROXY_AUTHZ_TOKEN": proxy_token,
        "WDG_PROXY_CONFIG_PATH": str(root / "proxy.json"), "WDG_SOURCES_CONFIG_PATH": str(root / "sources.json"),
        "WDG_EXPORTERS_CONFIG_PATH": str(exporters), "WDG_BACKUP_DIR": str(root / "backups"),
    }
    with launch(["kujo", "run", "--interpreter", "dashboard_server.kujo"], checkout, environment) as server:
        readiness(server, port, "/readyz")
        assert request(port, "POST", "/telemetry/v2/batches", batch=batch)[0] in (401, 403)
        for expected in (False, True):
            status, data = request(port, "POST", "/telemetry/v2/batches", token=token, batch=batch)
            assert status == 200, (status, data)
            assert json.loads(data)["data"]["deduplicated"] == expected
        status, data = request(port, "GET", "/api/telemetry/v2/records?producer=citadel", token=token)
        assert status == 200
        [item] = json.loads(data)["data"]["records"]
        record = item["record"]
        expected_attributes = {f"citadel.check.{name}": "verified" for name in ("index", "evidence", "ledger")}
        assert all(record["attributes"].get(key) == value for key, value in expected_attributes.items()), record["attributes"]
        assert record["references"] == [] and record["content"] == [] and record["privacy"]["content_mode"] == "off"
    version = subprocess.check_output(["git", "-C", checkout, "rev-parse", "HEAD"], text=True, timeout=5).strip()
    return {"watchdog_commit": version, "authenticated_records": 1, "unauthenticated_batch_denied": True,
            "exact_replay_deduplicated": True, "content_mode": "off"}


def verify_lens(root, home, executable):
    port = free_port()
    lens_cwd = executable.parent
    with launch([REPO / "citadel", "--json", "start", str(port)], REPO,
                {**os.environ, "CITADEL_HOME": str(home)}) as server:
        ready, _, _ = select.select([server.stdout], [], [], 15)
        if not ready:
            raise RuntimeError("Citadel did not announce readiness")
        startup = json.loads(server.stdout.readline())["result"]
        readiness(server, port, "/")
        base, token = startup["url"], startup["access_code"]
        subprocess.run([executable, "check", base, "--ready-selector", "#access", "--accessibility", "--check-links",
                        "--out", root / "check", "--json"], stdout=subprocess.DEVNULL, check=True, timeout=120, cwd=lens_cwd)
        flow = {
            "name": "Citadel synthetic diagnostics", "url": base, "viewports": ["desktop", "mobile"],
            "allow_external": False, "allow_destructive": False, "timeout_seconds": 5,
            "steps": [
                {"visit": base},
                {"type": {"selector": "#access-code", "value": token, "secret": True}},
                {"click": {"selector": "#connect button", "safe": True}},
                {"wait_for_selector": "#vault-access:not([hidden]) #unlock button:not([disabled])"},
                {"type": {"selector": "#passphrase", "value": PASSWORD, "secret": True}},
                {"click": {"selector": "#unlock button", "safe": True}},
                {"wait_for_selector": "#workstation:not([hidden])"},
                {"click": {"selector": "nav button[data-view=diagnostics]", "safe": True}},
                {"wait_for_text": "Active network workers"},
                {"click": {"selector": "button:has-text('Run scoped checks')", "safe": True}},
                {"wait_for_selector": '#results div:has(> h3:text-is("Diagnostic check history")) > ol > li'},
                {"click": {"selector": "#lock", "safe": True}},
                {"wait_for_selector": "#access:not([hidden])"},
                {"assert_not_selector": "#results .detail-grid"},
                {"assert_no_console_errors": True},
            ],
        }
        # Mobile uses the compact navigation disclosure before selecting the view.
        variants = {"desktop": flow["steps"], "mobile": flow["steps"][:7] + [
            {"click": {"selector": "#nav-toggle", "safe": True}},
        ] + flow["steps"][7:]}
        for name, steps in variants.items():
            source = root / f"{name}-input.json"
            source.write_text(json.dumps({**flow, "viewports": [name], "steps": steps}))
            output = root / f"flow-{name}"
            subprocess.run([executable, "flow", source, "--validate", "--json"], stdout=subprocess.DEVNULL,
                           check=True, timeout=45, cwd=lens_cwd)
            completed = subprocess.run([executable, "flow", source, "--execute", "--json", "--out", output],
                                       capture_output=True, text=True, timeout=120, cwd=lens_cwd)
            if completed.returncode != 0:
                # Report tool details only after removing both fixture credentials.
                report = output / "lens-report.md"
                details = report.read_text() if report.is_file() else completed.stdout + completed.stderr
                safe = details.replace(token, "[redacted]").replace(PASSWORD, "[redacted]")
                raise RuntimeError(f"Lens {name} flow exit {completed.returncode}: {safe[-4000:]}")
            events = json.loads((output / "network.json").read_text())
            # Lock deliberately cancels an in-flight Citadel API request.
            cancelled = {"url": base + "api/v1/operations", "status": None, "failure_text": "net::ERR_ABORTED"}
            if len(events) > 1 or any(any(event.get(key) != value for key, value in cancelled.items()) for event in events):
                raise RuntimeError(f"Lens {name} recorded unexpected failed network requests")
            for path in output.rglob("*"):
                if path.suffix in (".json", ".md", ".html"):
                    contents = path.read_text()
                    assert token not in contents and PASSWORD not in contents
    version = subprocess.check_output([executable, "--version"], text=True, timeout=10, cwd=lens_cwd).splitlines()[0]
    return {"version": version, "viewports": ["desktop", "mobile"], "locked_page_check": "passed",
            "scoped_diagnostics_flow": "passed", "artifact_credential_scan": "passed"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watchdog-repo", type=Path)
    parser.add_argument("--lens", type=Path)
    args = parser.parse_args()
    if not (args.watchdog_repo or args.lens):
        parser.error("provide --watchdog-repo or --lens")
    with tempfile.TemporaryDirectory(prefix="citadel-observability-") as directory:
        root = Path(directory).resolve()
        home = root / "citadel"
        scope = fixture(home)
        result = {}
        if args.watchdog_repo:
            result["watchdog"] = verify_watchdog(root, home, scope, args.watchdog_repo.resolve())
        if args.lens:
            result["lens"] = verify_lens(root, home, args.lens.resolve())
        print(json.dumps(result, indent=2))
