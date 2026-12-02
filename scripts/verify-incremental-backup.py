#!/usr/bin/env python3
"""Verify optional incremental backup clones and an independently restorable snapshot."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from benchmark import PASSWORD, REPO, invoke


def main():
    if not __debug__:
        raise SystemExit("Run the incremental fixture with Python assertions enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect-clones", type=int, choices=(0, 1), required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="citadel-incremental-") as temporary:
        root = Path(temporary).resolve()
        live = root / "live"
        base = root / "base"
        incremental = root / "incremental"
        separate = root / "restored"
        bad = root / "rejected"
        for path in (base, incremental, separate, bad):
            path.mkdir(mode=0o700)
        _, created = invoke(live, "vault-create", name="Incremental synthetic vault")
        vault = created["vault"]
        _, scope = invoke(live, "compartment-create", vault=vault, name="Originals", classification=0)
        access = {"vault": vault, "compartment": scope["id"]}
        _, old = invoke(live, "import-text", **access, title="Existing original", source="First synthetic original.")
        invoke(live, "backup-create", vault=vault, destination=str(base))
        replacement = "replacement incremental fixture credential"
        invoke(live, "rewrap", vault=vault, new_passphrase=replacement)
        _, new = invoke(live, "import-text", **access, passphrase=replacement, title="New original",
                        source="Second synthetic original.")
        args_live = {"vault": vault, "passphrase": replacement, "incremental_base": str(base)}
        try:
            invoke(live, "backup-create", **args_live, destination=str(bad))
        except subprocess.CalledProcessError as failure:
            assert json.loads(failure.stdout)["ok"] is False
        else:
            raise AssertionError("incremental base accepted the wrong credential")
        assert not (bad / vault).exists() and not (bad / f".citadel-backup-{vault}").exists()

        request = {**args_live, "destination": str(incremental), "base_passphrase": PASSWORD}
        prepared = subprocess.run([REPO / "citadel", "--json", "backup", "create", "--stdin"],
                                  input=json.dumps(request) + "\n", text=True, capture_output=True, check=True,
                                  env={**os.environ, "CITADEL_HOME": str(live)}, timeout=90)
        receipt = json.loads(prepared.stdout)["result"]
        assert receipt["cloned_objects"] == args.expect_clones, receipt["cloned_objects"]
        previous = base / vault / "objects" / old["id"]
        current = incremental / vault / "objects" / old["id"]
        assert previous.read_bytes() == current.read_bytes()
        assert previous.stat().st_ino != current.stat().st_ino and current.stat().st_nlink == 1
        assert (incremental / vault / "objects" / new["id"]).is_file()

        before = current.read_bytes()
        with previous.open("r+b") as changed_old_copy:
            changed_old_copy.write(bytes([before[0] ^ 1]))
        assert current.read_bytes() == before
        if args.expect_clones:
            try:
                invoke(live, "backup-create", **args_live, destination=str(bad), base_passphrase=PASSWORD)
            except subprocess.CalledProcessError as failure:
                assert json.loads(failure.stdout)["ok"] is False
            else:
                raise AssertionError("incremental backup accepted damaged cloned ciphertext")
            assert not (bad / vault).exists()
            _, resumed = invoke(live, "backup-create", vault=vault, passphrase=replacement,
                                destination=str(bad), resume=True)
            assert resumed["cloned_objects"] == 0
        base.rename(root / "offline-base")
        _, verified = invoke(live, "backup-verify", vault=vault, passphrase=replacement, source=str(incremental),
                             require_manifest=True)
        assert verified["objects_verified"] == 2
        invoke(separate, "backup-restore", vault=vault, passphrase=replacement, source=str(incremental),
               require_manifest=True)
        for record in (old, new):
            _, proof = invoke(separate, "evidence-verify", **access, passphrase=replacement, id=record["id"])
            assert proof["verified"]
        print(json.dumps({"cloned_objects": receipt["cloned_objects"], "verified_originals": 2,
                          "independent_restore": True, "base_credential_enforced": True,
                          "damaged_clone_rejected_and_resumed": bool(args.expect_clones)}))


if __name__ == "__main__":
    main()
