#!/usr/bin/env python3
"""Build and recheck a private Intel preview disk image from a pinned app."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from native_macos import INTEL_RUNTIME, digest, verify_bundle, verify_runtime_notices

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.1.0-alpha.2"
GUIDE = ROOT / "docs/alpha-2.md"
LAUNCH = ROOT / "scripts/Start-Demo.command"


def validate(app, pin):
    count = verify_bundle(app, pin)
    resources = app / "Contents/Resources"
    manifest = json.loads((resources / "manifest.json").read_bytes())
    if manifest["version"] != VERSION or manifest["architecture"] != "x86_64":
        raise ValueError("Expected the Intel alpha 2 build.")
    if digest(resources / "bin/kujo") != INTEL_RUNTIME:
        raise ValueError("Unexpected runtime digest.")
    verify_runtime_notices(resources, INTEL_RUNTIME)
    ocr = (resources / "workstation/.build/citadel-ocr-worker").is_file()
    expected = set(manifest["libraries"]) | {"kujo"}
    if ocr:
        expected.add("eng.traineddata")
    notices = manifest["third_party_notices"]
    if set(notices) != expected or set(manifest["source_dependency_sha256"]) != expected:
        raise ValueError("Incomplete notice coverage.")
    for name, notice in notices.items():
        files = notice["files"]
        if (not files or notice["source_sha256"] != manifest["source_dependency_sha256"][name]
                or any(path not in manifest["sha256"] or not path.startswith(f"Resources/Notices/{name}/")
                       for path in files)):
            raise ValueError("Notice does not match the packaged dependency.")
    return {"variant": "ocr" if ocr else "standard", "manifest_sha256": pin,
            "files": count, "notices": len(notices), "version": VERSION}


def image(*args):
    subprocess.run(["/usr/bin/hdiutil", *args], check=True, stdout=subprocess.DEVNULL, timeout=180)


def package(app, pin, output):
    report = validate(app, pin)
    name = f"Citadel-{VERSION}-macos-x86_64-{report['variant']}.dmg"
    destination = output / name
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(dir=output) as temporary:
        work = Path(temporary)
        folder = work / "source/Citadel Test"
        folder.mkdir(parents=True)
        shutil.copy2(GUIDE, folder / "README.md")
        shutil.copy2(LAUNCH, folder / LAUNCH.name)
        subprocess.run(["/usr/bin/ditto", "--norsrc", app, folder / "Citadel.app"], check=True)
        dmg = work / name
        image("create", "-fs", "HFS+", "-format", "UDZO", "-volname", "Citadel Preview",
              "-srcfolder", folder.parent, dmg)
        image("verify", dmg)
        mount = work / "mount"
        mount.mkdir()
        image("attach", "-readonly", "-nobrowse", "-noautoopen", "-mountpoint", mount, dmg)
        try:
            installed = mount / folder.name
            if (validate(installed / "Citadel.app", pin) != report
                    or digest(installed / "README.md") != digest(GUIDE)
                    or digest(installed / LAUNCH.name) != digest(LAUNCH)
                    or not os.access(installed / LAUNCH.name, os.X_OK)):
                raise ValueError("Mounted preview did not match the staging inputs.")
        finally:
            image("detach", mount)
        report.update(image=name, sha256=digest(dmg), mounted_read_only=True)
        os.link(dmg, destination)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(package(args.app.absolute(), args.manifest_sha256, args.output_dir.absolute())))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
