#!/usr/bin/env python3
"""Verify import, backup and restore recovery on a disposable 16 MiB macOS RAM disk."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import subprocess
import tempfile

from benchmark import invoke, write_fixture

VOLUME_BYTES = 16 * (1 << 20)
PRESSURE_HEADROOM = 512 * 1024
DISKUTIL = "/usr/sbin/diskutil"
HDIUTIL = "/usr/bin/hdiutil"


def disk_info(device):
    return plistlib.loads(subprocess.check_output([DISKUTIL, "info", "-plist", device], timeout=20))


def available_bytes(path):
    stats = os.statvfs(path)
    return stats.f_bavail * stats.f_frsize


def fill(path, amount):
    chunk = b"f" * (1 << 20)
    with path.open("xb") as stream:
        while amount > 0:
            count = min(amount, len(chunk))
            stream.write(chunk[:count])
            amount -= count
        stream.flush()
        os.fsync(stream.fileno())


@contextmanager
def disk_pressure(mount, input_bytes):
    pad = mount / "disposable-pad"
    try:
        fill(pad, available_bytes(mount) - PRESSURE_HEADROOM)
        available = available_bytes(mount)
        assert available < input_bytes
        yield available
    finally:
        pad.unlink(missing_ok=True)


def require_rejected(home, operation, **fields):
    try:
        invoke(home, operation, **fields)
    except subprocess.CalledProcessError as error:
        assert json.loads(error.stdout)["ok"] is False, operation
    else:
        raise AssertionError(f"{operation} unexpectedly succeeded")


def verify_import(mount, source):
    home = mount / "vaults"
    _, vault = invoke(home, "vault-create", name="Synthetic pressure vault")
    _, scope = invoke(home, "compartment-create", **vault, name="Recovery fixture", classification=0)
    access = {**vault, "compartment": scope["id"]}
    _, first = invoke(home, "import-text", **access, title="Verified earlier original", source="Synthetic known source")
    _, before = invoke(home, "verify", **vault)
    with disk_pressure(mount, source.stat().st_size) as available:
        require_rejected(home, "import-file", **access, title="Pressure import", source=str(source))
    _, after = invoke(home, "verify", **vault)
    assert after == before and after["objects_verified"] == 1
    assert not after["unreferenced_ciphertext"]
    _, preserved = invoke(home, "evidence-verify", **access, id=first["id"])
    assert preserved["verified"]
    invoke(home, "import-file", **access, title="Pressure import", source=str(source))
    _, recovered = invoke(home, "verify", **vault)
    assert recovered["objects_verified"] == 2 and not recovered["unreferenced_ciphertext"]
    return {"volume_bytes": VOLUME_BYTES, "available_bytes_before_import": available,
            "attempted_input_bytes": source.stat().st_size, "failed_import_preserved_catalog": True,
            "previous_and_retried_originals_verified": recovered["objects_verified"]}


def staged_snapshot_under_pressure(mount, home, target, source_catalog, operation, kind, minimum_bytes, **fields):
    vault = fields["vault"]
    staged = target / f".citadel-{kind}-{vault}"
    published = target / vault
    previous_catalog = source_catalog.read_bytes()
    with disk_pressure(mount, minimum_bytes) as available:
        require_rejected(home, operation, **fields)
        assert not published.exists()
        assert (staged / ".snapshot-plan.json").is_file() and (staged / "objects").is_dir()
    assert source_catalog.read_bytes() == previous_catalog
    # An explicit resume should be required even when space is available again.
    require_rejected(home, operation, **fields)
    invoke(home, operation, **fields, resume=True)
    assert published.is_dir() and not staged.exists()
    return available


def verify_snapshot_recovery(mount, source):
    home = source.parent / "source-vaults"
    backup = mount / "backups"
    restore = mount / "restored"
    for directory in (backup, restore):
        directory.mkdir(mode=0o700)
    _, vault = invoke(home, "vault-create", name="Synthetic snapshot pressure vault")
    _, scope = invoke(home, "compartment-create", **vault, name="Snapshot originals", classification=0)
    access = {**vault, "compartment": scope["id"]}
    _, earlier = invoke(home, "import-text", **access, title="Prior original", source="Synthetic verified reading")
    _, large = invoke(home, "import-file", **access, title="Snapshot stream", source=str(source))
    _, checkpoint = invoke(home, "ledger-checkpoint", **vault)
    trust = {"checkpoint": checkpoint, "trusted_public_key": checkpoint["public_key"]}
    size = source.stat().st_size
    live_catalog = home / vault["vault"] / "vault.json"
    backup_space = staged_snapshot_under_pressure(
        mount, home, backup, live_catalog, "backup-create", "backup", size, **vault, destination=str(backup))
    _, archive = invoke(home, "backup-verify", **vault, **trust, source=str(backup))
    assert archive["health"] == "verified" and archive["objects_verified"] == 2 and archive["anchor"]["verified"]

    stored = backup / vault["vault"]
    before_restore = {item.relative_to(stored): hashlib.sha256(item.read_bytes()).hexdigest()
                      for item in stored.rglob("*") if item.is_file()}
    original_catalog = live_catalog.read_bytes()
    restore_space = staged_snapshot_under_pressure(
        mount, restore, restore, stored / "vault.json", "backup-restore", "restore", size,
        **vault, **trust, source=str(backup))
    _, restored = invoke(restore, "verify", **vault, **trust)
    assert restored["objects_verified"] == 2 and restored["anchor"]["verified"]
    for record in (earlier, large):
        _, proof = invoke(restore, "evidence-verify", **access, id=record["id"])
        assert proof["verified"] and proof["evidence"]["sha256"] == record["object"]["sha256"]
    assert live_catalog.read_bytes() == original_catalog
    after_restore = {item.relative_to(stored): hashlib.sha256(item.read_bytes()).hexdigest()
                     for item in stored.rglob("*") if item.is_file()}
    assert after_restore == before_restore
    return {"available_bytes_before_backup": backup_space, "available_bytes_before_restore": restore_space,
            "unfinished_stages_remained_unpublished": True, "explicit_resumes_completed": True,
            "archive_and_restored_originals_verified": restored["objects_verified"],
            "historical_checkpoint_verified": True, "source_catalog_and_backup_unchanged_by_restore": True}


def main():
    if not __debug__:
        raise SystemExit("Run the disk-pressure fixture with Python assertions enabled.")
    with tempfile.TemporaryDirectory(prefix="citadel-pressure-input-") as work:
        source = Path(work) / "synthetic.bin"
        write_fixture(source, 2)
        device = subprocess.check_output([HDIUTIL, "attach", "-nomount", "ram://32768"], text=True, timeout=20).strip()
        if not re.fullmatch(r"/dev/disk\d+", device):
            raise RuntimeError("unexpected newly created RAM device")
        info = disk_info(device)
        if (info.get("VirtualOrPhysical"), info.get("BusProtocol"), info.get("WholeDisk"), info.get("Size")) != (
            "Virtual", "Disk Image", True, VOLUME_BYTES
        ):
            raise RuntimeError("refusing to format or detach an unexpected device")
        try:
            name = "CitadelPressure-" + secrets.token_hex(4)
            subprocess.run([DISKUTIL, "eraseVolume", "HFS+", name, device], check=True, capture_output=True, timeout=45)
            info = disk_info(device)
            mount = Path(info["MountPoint"])
            if mount != Path("/Volumes") / name:
                raise RuntimeError("unexpected mount path for synthetic volume")
            imported = verify_import(mount, source)
            print(json.dumps({**imported, "filesystem": info["FilesystemName"],
                              "backup_restore": verify_snapshot_recovery(mount, source)}, indent=2))
        finally:
            subprocess.run([HDIUTIL, "detach", device], check=True, capture_output=True, timeout=20)


if __name__ == "__main__":
    main()
