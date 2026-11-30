#!/usr/bin/env python3
"""Build an unsigned local macOS application bundle from installed dependencies."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import subprocess
import tempfile

REPO = Path(__file__).resolve().parents[1]
SYSTEM_PREFIXES = ("/System/Library/", "/usr/lib/")


def command(*args):
    return subprocess.check_output(args, text=True, timeout=45).strip()


def install_names(binary):
    lines = command("/usr/bin/otool", "-L", binary).splitlines()
    return [line.split(" (compatibility version", 1)[0].strip() for line in lines if line.startswith("\t")]


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            result.update(block)
    return result.hexdigest()


def bundle_dependencies(host, frameworks):
    copies = {}

    def relocate(binary, identity=None):
        for name in install_names(binary):
            if name == identity or name.startswith(SYSTEM_PREFIXES):
                continue
            original = Path(name)
            if not original.is_absolute() or not original.is_file():
                raise ValueError(f"Unsupported native install name: {name}")
            target = frameworks / original.name
            resolved = original.resolve(strict=True)
            if target.name in copies:
                if copies[target.name] != resolved:
                    raise ValueError(f"Native dependency name collision: {target.name}")
            else:
                copies[target.name] = resolved
                install_id = command("/usr/bin/otool", "-D", original).splitlines()[1]
                shutil.copyfile(resolved, target)
                target.chmod(0o644)
                relocate(target, install_id)
                command("/usr/bin/install_name_tool", "-id", "@loader_path/" + target.name, target)
            relative = os.path.relpath(target, binary.parent)
            command("/usr/bin/install_name_tool", "-change", name, "@loader_path/" + relative, binary)

    relocate(host)
    return list(copies)


def publish(candidate, destination):
    # RENAME_EXCL provides atomic publication and preserves an existing package.
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(os.fsencode(candidate), os.fsencode(destination), 0x00000004):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), destination)


def package(destination, runtime):
    host = REPO / ".build/citadel-host"
    if not host.is_file():
        raise ValueError("Run ./scripts/build before packaging Citadel.")
    if command(runtime, "--version") != "kujo 1.10.0":
        raise ValueError("Citadel requires the Kujo 1.10.0 runtime.")
    if any(not name.startswith(SYSTEM_PREFIXES) for name in install_names(runtime)):
        raise ValueError("The selected Kujo executable depends on libraries outside macOS.")
    architecture = platform.machine()
    for binary in (host, runtime):
        if architecture not in command("/usr/bin/lipo", "-archs", binary).split():
            raise ValueError(f"{binary.name} does not support the current build architecture.")
    version = re.search(r'const VERSION := "([0-9.]+)(?:-[^"]+)?"', (REPO / "src/main.kujo").read_text())
    if not version:
        raise ValueError("Missing Citadel application version.")

    with tempfile.TemporaryDirectory(prefix=".citadel-package-", dir=destination.parent) as work:
        candidate = Path(work) / destination.name
        contents = candidate / "Contents"
        macos = contents / "MacOS"
        frameworks = contents / "Frameworks"
        resources = contents / "Resources"
        bin_dir = resources / "bin"
        workstation = resources / "workstation"
        for path in (macos, frameworks, bin_dir, workstation / ".build"):
            path.mkdir(parents=True)
        for name in ("src", "ui"):
            shutil.copytree(REPO / name, workstation / name)
        shutil.copy2(REPO / "citadel", workstation / "citadel")
        bundled_host = Path(shutil.copy2(host, workstation / ".build/citadel-host"))
        shutil.copy2(runtime, bin_dir / "kujo")
        libraries = bundle_dependencies(bundled_host, frameworks)
        command("/usr/bin/cc", "-fobjc-arc", "-O2", "-Wall", "-Wextra", "-Werror",
                REPO / "desktop/Citadel.m", "-framework", "AppKit", "-framework", "WebKit",
                "-framework", "Security", "-o", macos / "Citadel")
        info = {
            "CFBundleDisplayName": "Citadel", "CFBundleExecutable": "Citadel",
            "CFBundleIdentifier": "ai.kujolang.citadel", "CFBundleName": "Citadel",
            "CFBundlePackageType": "APPL", "CFBundleShortVersionString": version.group(1),
            "CFBundleVersion": version.group(1), "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
            "NSPrincipalClass": "NSApplication",
        }
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
        manifest = {
            "version": version.group(1), "architecture": architecture, "runtime": "kujo 1.10.0",
            "libraries": sorted(libraries),
            "sha256": {path.relative_to(contents).as_posix(): digest(path)
                       for path in sorted(contents.rglob("*")) if path.is_file()},
        }
        (resources / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        publish(candidate, destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=REPO / ".build/Citadel.app")
    parser.add_argument("--runtime", type=Path, default=shutil.which("kujo"))
    args = parser.parse_args()
    destination = args.output.expanduser().absolute()
    if platform.system() != "Darwin" or destination.suffix != ".app":
        parser.error("provide a macOS .app output path")
    if not args.runtime or not destination.parent.is_dir() or destination.exists() or destination.is_symlink():
        parser.error("provide an installed Kujo runtime and a new .app path inside an existing directory")
    try:
        print(package(destination, Path(args.runtime).resolve(strict=True)))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
