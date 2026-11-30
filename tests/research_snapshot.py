"""Verify a synthetic collection through the CLI, Firewall, native lease and storage."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def verify(executable, root, live):
    password = "fictional Meridian research password"
    env = {**os.environ, "CITADEL_HOME": root}

    def request(operation, **fields):
        payload = json.dumps(dict(operation=operation, passphrase=password, **fields))
        process = subprocess.run([executable, "request"], input=payload, capture_output=True,
                                 text=True, timeout=20, check=True, env=env)
        result = json.loads(process.stdout)
        assert result["ok"], result
        return result["result"]

    vault = request("vault-create", name="Synthetic research")["vault"]
    compartment = request("compartment-create", vault=vault, name="Public standards", classification=0)["id"]
    scope = dict(vault=vault, compartment=compartment)
    url = "https://example.com/specs/fixture.txt"
    body = b"Fictional Meridian research calibration is 42 units.\n"
    if live:
        url = "https://www.rfc-editor.org/rfc/rfc9309.txt"
    terms = "IETF Trust RFC publication for local standards reference" if live else "Synthetic fixture terms"
    review = request("research-review", **scope, url=url, title="Fixture standard", category="specification",
                     reliability="primary", terms_note=terms, terms_reviewed=True,
                     interval_ms=900000)
    source = request("research-enable", **scope, id=review["id"], destination=url, sha256=review["sha256"],
                     confirmed=True)
    if not live:
        request("worker-configure", confirmed=True, limits={"concurrency": 1, "queue_capacity": 0, "wait_ms": 100})
        with (Path(root) / ".worker-run-0.lock").open("a+b") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            assert request("research-tick", **scope, confirmed=True) == {
                "status": "worker-busy", "code": "worker_queue_full"
            }
        assert request("research-list", **scope)["sources"][0]["history"] == []
    collected = request("research-tick", **scope, confirmed=True)
    assert collected["status"] == "changed", collected
    digest = collected["sha256"]
    if not live:
        assert digest == hashlib.sha256(body).hexdigest(), collected
    assert source["id"] == collected["source_id"]
    evidence = request("evidence-verify", **scope, id=collected["id"])
    assert evidence["verified"] and evidence["evidence"]["sha256"] == digest, evidence
    if not live:
        assert evidence["evidence"]["bytes"] == len(body), evidence
    inspection = request("inspect", **scope, id=collected["id"], include_model=True)
    if live:
        assert "Robots Exclusion Protocol" in inspection["body"], "RFC title missing"
    else:
        assert inspection["body"] == body.decode()
    provenance = inspection["details"]["research_source"]
    assert provenance["url"] == url and provenance["sha256"] == digest and provenance["reliability"] == "primary"
    history = request("research-list", **scope)["sources"][0]["history"]
    assert len(history) == 1 and history[0]["id"] == collected["id"], history
    assert request("research-collect", **scope, id=source["id"], confirmed=True)["status"] == "rate-limited"
    assert request("research-tick", **scope, confirmed=True)["status"] == "idle"
    validated = request("storage-validate", vault=vault)
    assert validated["objects_verified"] == 1 and not validated["unreferenced_ciphertext"], validated
    if live:
        print(json.dumps({"url": url, "sha256": digest, "bytes": evidence["evidence"]["bytes"], "verified": True}))


with tempfile.TemporaryDirectory(prefix="citadel-research-") as directory:
    verify(Path(sys.argv[1]).resolve(), directory, sys.argv[2:] == ["--live"])
print("research snapshot verification passed")
