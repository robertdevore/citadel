#!/usr/bin/env python3
"""Verify and restore a synthetic encrypted backup from kernel read-only media."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from benchmark import invoke


def image_command(*args):
    return subprocess.run(["hdiutil", *args], capture_output=True, check=True, timeout=60)


def private(parent, name):
    directory = parent / name
    directory.mkdir(mode=0o700)
    return directory


def rejected(home, operation, **fields):
    try:
        invoke(home, operation, **fields)
    except subprocess.CalledProcessError as failure:
        assert json.loads(failure.stdout)["ok"] is False
    else:
        raise AssertionError(f"{operation} unexpectedly accepted the source")


def main():
    if not __debug__:
        raise SystemExit("Run the media fixture with Python assertions enabled.")
    with tempfile.TemporaryDirectory(prefix="citadel-readonly-") as temporary:
        workspace = Path(temporary).resolve()
        live = workspace / "live"
        rehearsed = private(workspace, "rehearsed")
        restored = private(workspace, "restored")
        selected = private(workspace, "selected")
        replica = private(workspace, "replica")
        image_root = private(workspace, "image-source")
        backups = private(image_root, "backups")
        mount = private(workspace, "mount")
        _, created = invoke(live, "vault-create", name="Synthetic archive vault")
        vault = created["vault"]
        _, scope = invoke(live, "compartment-create", vault=vault, name="Synthetic records", classification=0)
        access = {"vault": vault, "compartment": scope["id"]}
        _, original = invoke(live, "import-text", **access, title="Archive fixture", source="Synthetic field card.")
        _, recovery = invoke(live, "recovery-enable", vault=vault, confirmed=True)
        _, checkpoint = invoke(live, "ledger-checkpoint", vault=vault)
        _, old_backup = invoke(live, "backup-create", vault=vault, destination=str(backups))
        latest = private(workspace, "latest")
        invoke(live, "backup-create", vault=vault, destination=str(latest))
        corrupt = private(image_root, "corrupt")
        shutil.copytree(backups / vault, corrupt / vault)
        with (corrupt / vault / "backup-manifest.json").open("ab") as stream:
            stream.write(b"synthetic damage")

        image = workspace / "media.dmg"
        image_command("create", "-srcfolder", str(image_root), "-fs", "HFS+", "-format", "UDRO", str(image))
        digest = hashlib.sha256(image.read_bytes()).digest()
        live_catalog = live / vault / "vault.json"
        before = live_catalog.read_bytes()
        image_command("attach", "-readonly", "-owners", "on", "-nobrowse", "-mountpoint", str(mount), str(image))
        try:
            media = mount / "backups"
            assert os.statvfs(media).f_flag & os.ST_RDONLY
            lock = media / vault / ".lock"
            assert not lock.exists()
            source = {"vault": vault, "source": str(media)}
            _, verified = invoke(live, "backup-verify", **source, require_manifest=True, checkpoint=checkpoint,
                                 trusted_public_key=checkpoint["public_key"])
            assert verified["objects_verified"] == 1 and verified["anchor"]["verified"]
            assert media.stat().st_dev != replica.stat().st_dev
            _, replicated = invoke(live, "backup-replicate", **source, destination=str(replica), confirmed=True)
            assert replicated["snapshot_id"] == verified["backup_id"] and replicated["cloned_objects"] == 0
            _, verified_copy = invoke(live, "backup-verify", vault=vault, source=str(replica), require_manifest=True)
            assert verified_copy["manifest_sha256"] == verified["manifest_sha256"]
            _, health = invoke(live, "backup-health", **source, max_age_ms=1)
            assert health["health"] == "stale" and health["objects_verified"] == 1
            rejected(live, "backup-verify", **source, passphrase="wrong synthetic backup passphrase")
            rejected(live, "backup-verify", vault=vault, source=str(mount / "corrupt"))
            _, trial = invoke(live, "backup-rehearse", **source, destination=str(rehearsed))
            assert trial["rehearsed"] and trial["restored_verification"]["objects_verified"] == 1
            replacement = "synthetic replacement backup passphrase"
            invoke(restored, "backup-restore", **source, recovery_token=recovery["recovery_token"],
                   new_passphrase=replacement, confirmed=True)
            _, rehearsal_original = invoke(rehearsed, "evidence-verify", **access, id=original["id"])
            _, restored_original = invoke(restored, "evidence-verify", **access, id=original["id"], passphrase=replacement)
            assert rehearsal_original["verified"] and restored_original["verified"]
            _, partial = invoke(selected, "backup-restore-compartment", **source, compartment=scope["id"],
                                name="Selective media recovery", new_passphrase=replacement, confirmed=True)
            assert partial["vault"] != vault and partial["objects"] == 1
            _, selected_original = invoke(selected, "evidence-verify", vault=partial["vault"],
                                          compartment=scope["id"], id=original["id"], passphrase=replacement)
            assert selected_original["verified"]
            rejected(restored, "backup-restore", **source)
            policy = {"vault": vault, "snapshots": [{"source": str(media)}, {"source": str(latest)}],
                      "keep_latest": 1, "older_than_ms": 1}
            _, plan = invoke(live, "backup-retention-plan", **policy)
            assert plan["eligible_count"] == 1 and plan["snapshots"][0]["eligible"]
            rejected(live, "backup-retire", **policy, backup_id=old_backup["snapshot_id"],
                     review_digest=plan["review_digest"], confirmed=True)
            assert (media / vault).is_dir()
            assert not lock.exists() and live_catalog.read_bytes() == before
        finally:
            image_command("detach", str(mount))
        assert hashlib.sha256(image.read_bytes()).digest() == digest
        print("Read-only backup verified, restored, selectively recovered, replicated, and protected from retirement without source writes")


if __name__ == "__main__":
    main()
