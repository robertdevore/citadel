"""Verify an Intel macOS development package with a disposable synthetic vault."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile

from integration import office_bundle, word_document


def main():
    if not __debug__:
        raise SystemExit("Run desktop verification with Python assertions enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    contents = parser.parse_args().app.resolve(strict=True) / "Contents"
    resources = contents / "Resources"
    manifest = json.loads((resources / "manifest.json").read_text())
    observed = {path.relative_to(contents).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in contents.rglob("*") if path.is_file() and path != resources / "manifest.json"}
    if observed != manifest["sha256"]:
        raise SystemExit("Package file manifest did not verify")
    workstation = resources / "workstation"
    with tempfile.TemporaryDirectory(prefix="citadel-bundle-") as private:
        directory = Path(private)
        home = directory / "vaults"
        credentials = {"passphrase": "synthetic packaged vault passphrase"}
        environment = {"HOME": os.environ["HOME"], "TMPDIR": private,
                       "CITADEL_HOME": str(home), "PATH": str(resources / "bin") + ":/usr/bin:/bin"}

        def call(operation, **fields):
            payload = {"operation": operation, **credentials, **fields}
            result = subprocess.run([workstation / "citadel", "request"], text=True, capture_output=True,
                                    input=json.dumps(payload) + "\n", env=environment, timeout=30)
            outcome = json.loads(result.stdout)
            if result.returncode or not outcome["ok"]:
                raise RuntimeError(f"Packaged CLI operation failed: {operation}")
            return outcome["result"]

        credentials["vault"] = call("vault-create", name="Packaged synthetic vault")["vault"]
        scope = call("compartment-create", name="Document worker fixture", classification=1)["id"]
        document = directory / "synthetic.docx"
        document.write_bytes(office_bundle("docx", [("word/document.xml", word_document("Synthetic package receipt"))]))
        imported = call("import-file", compartment=scope, title="Packaged Office original", source=str(document))
        assert imported["details"]["processing"]["processor"] == "ooxml-docx/v1"
        proof = call("evidence-verify", compartment=scope, id=imported["id"])
        assert proof["verified"]
        result = subprocess.run([contents / "MacOS/Citadel", "--verify"], text=True, capture_output=True,
                                env=environment, timeout=30)
        if result.returncode:
            reason = next((line for line in result.stderr.splitlines()
                           if line.startswith("Citadel desktop verification failed")), "No desktop receipt")
            raise RuntimeError(reason)
        desktop = json.loads(result.stdout)
        assert desktop["webview_loaded"] and desktop["listener_stopped"] and desktop["listener_group_isolated"]
        with socket.socket() as probe:
            probe.settimeout(2)
            assert probe.connect_ex(("127.0.0.1", desktop["port"])) != 0
        assert call("verify")["objects_verified"] == 1
    print(json.dumps({"manifest_files_verified": len(observed), "runtime": manifest["runtime"],
                      "architecture": manifest["architecture"], "libraries": manifest["libraries"],
                      "packaged_office_worker_verified": True, "webview_loaded": True,
                      "isolated_listener_group": True, "listener_port_closed": True,
                      "vault_verified_after_exit": True}, indent=2))


if __name__ == "__main__":
    main()
