#!/usr/bin/env python3
"""Verify interrupted import recovery on a newly created 16 MiB macOS RAM disk."""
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


def verify(mount, source):
    home = mount / "vaults"
    _, vault = invoke(home, "vault-create", name="Synthetic pressure vault")
    _, scope = invoke(home, "compartment-create", **vault, name="Recovery fixture", classification=0)
    access = {**vault, "compartment": scope["id"]}
    _, first = invoke(home, "import-text", **access, title="Verified earlier original", source="Synthetic known source")
    _, before = invoke(home, "verify", **vault)
    floater = mount / "disposable-pad"
    try:
        fill(floater, available_bytes(mount) - 512 * 1024)
        available = available_bytes(mount)
        assert available < source.stat().st_size
        try:
            invoke(home, "import-file", **access, title="Pressure import", source=str(source))
        except subprocess.CalledProcessError as error:
            assert json.loads(error.stdout)["ok"] is False
        else:
            raise AssertionError("import unexpectedly published under disk pressure")
    finally:
        floater.unlink(missing_ok=True)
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


def main():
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
            print(json.dumps(verify(mount, source), indent=2))
        finally:
            subprocess.run([HDIUTIL, "detach", device], check=True, capture_output=True, timeout=20)


if __name__ == "__main__":
    main()
