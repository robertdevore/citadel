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
import stat
import subprocess
import tempfile

from native_macos import SYSTEM_PREFIXES, bundle_dependencies, command, digest, install_names, verify_native_versions, verify_runtime_notices


REPO = Path(__file__).resolve().parents[1]


def embedded_ocr_model_sha256(worker, architecture):
    if command("/usr/bin/lipo", "-archs", worker) != architecture:
        raise ValueError("Package the OCR worker built for the current architecture.")
    section = re.search(r"^\s*sectname __citadel_ocr\n\s*segname __DATA_CONST\n\s*addr 0x[0-9a-f]+\n"
                        r"\s*size (0x[0-9a-f]+)\n\s*offset (\d+)$",
                        command("/usr/bin/otool", "-l", worker), re.MULTILINE)
    if not section:
        raise ValueError("The OCR worker is missing its embedded English model.")
    size, offset = int(section[1], 16), int(section[2])
    if not 0 < size <= 16777216 or offset + size > worker.stat().st_size:
        raise ValueError("The OCR worker has an invalid English model section.")
    with worker.open("rb") as stream:
        stream.seek(offset)
        return hashlib.sha256(stream.read(size)).hexdigest()


def publish(candidate, destination):
    # RENAME_EXCL provides atomic publication and preserves an existing package.
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(os.fsencode(candidate), os.fsencode(destination), 0x00000004):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), destination)


def bundle_notices(manifest_path, source_hashes, resources):
    if manifest_path is None:
        return {}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("schema") != "citadel-third-party-notices/v1":
        raise ValueError("Unsupported third-party notice manifest.")
    components = manifest.get("components")
    if not isinstance(components, dict) or set(components) != set(source_hashes):
        raise ValueError("Notice manifest must cover every packaged dependency.")
    records = {}
    for name, sha256 in sorted(source_hashes.items()):
        entry = components[name]
        if not isinstance(entry, dict) or entry.get("sha256") != sha256:
            raise ValueError(f"Notice manifest binary hash mismatch for {name}.")
        files = entry.get("files")
        origin = entry.get("source")
        if not isinstance(origin, str) or not origin.strip() or not isinstance(files, list) or not files:
            raise ValueError(f"Missing notice source or files for {name}.")
        if any(not isinstance(file, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", file)
               for file in files) or len({file.casefold() for file in files}) != len(files):
            raise ValueError(f"Invalid notice file list for {name}.")
        source = manifest_path.parent / name
        if not source.is_dir() or source.is_symlink():
            raise ValueError(f"Missing regular notice directory for {name}.")
        target = resources / "Notices" / name
        target.mkdir(parents=True)
        paths = []
        for file in sorted(files):
            notice = source / file
            if not notice.is_file() or notice.is_symlink():
                raise ValueError(f"Expected a regular notice file for {name}: {file}.")
            data = notice.read_bytes()
            if not data.strip() or b"\0" in data:
                raise ValueError(f"Expected a plain text notice for {name}: {file}.")
            (target / file).write_bytes(data)
            paths.append(f"Resources/Notices/{name}/{file}")
        records[name] = {"source": origin, "source_sha256": sha256, "files": paths}
    verify_runtime_notices(resources, source_hashes["kujo"])
    return records


def copy_workstation_sources(destination):
    inventory = (REPO / "scripts/workstation-files.txt").read_bytes()
    names = inventory.decode("utf-8").splitlines()
    if not names or names != sorted(set(names)):
        raise ValueError("Workstation inventory must contain sorted, unique file paths.")
    for name in names:
        relative = Path(name)
        if not relative.parts or relative.is_absolute() or ".." in relative.parts or relative.as_posix() != name:
            raise ValueError(f"Invalid workstation inventory path: {name!r}")
        source = REPO / relative
        if source.resolve(strict=True) != source or not source.is_file():
            raise ValueError(f"Workstation input must be a regular file without symlink components: {name}")
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return hashlib.sha256(inventory).hexdigest()


def package(destination, runtime, with_ocr, notices=None, *, runtime_sha256=None):
    host = REPO / ".build/citadel-host"
    if not host.is_file():
        raise ValueError("Run ./scripts/build before packaging Citadel.")
    ocr = REPO / ".build/citadel-ocr-worker"
    if with_ocr and not ocr.is_file():
        raise ValueError("Run ./scripts/build-ocr before packaging with OCR.")
    if with_ocr and ocr.is_symlink():
        local_worker = ocr.resolve(strict=True)
        if local_worker.parent.parent == ocr.parent.resolve() and local_worker.parent.name.startswith("ocr."):
            ocr = local_worker.parent / "raw/citadel-ocr-worker"
    native = [host, ocr] if with_ocr else [host]
    architecture = platform.machine()
    for binary in native:
        if architecture not in command("/usr/bin/lipo", "-archs", binary).split():
            raise ValueError(f"{binary.name} does not support the current build architecture.")
    version = re.search(r'const VERSION := "([0-9.]+)(-[a-z0-9.]+)?"', (REPO / "src/main.kujo").read_text())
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
        bundled_runtime = bin_dir / "kujo"
        command("/bin/cp", "-c", "-p", runtime, bundled_runtime)
        runtime_digest = digest(bundled_runtime)
        if runtime_sha256 is not None and runtime_digest != runtime_sha256:
            raise ValueError("The staged Kujo executable does not match the expected SHA-256.")
        if architecture not in command("/usr/bin/lipo", "-archs", bundled_runtime).split():
            raise ValueError("The staged Kujo executable does not support the current build architecture.")
        if any(not name.startswith(SYSTEM_PREFIXES) for name in install_names(bundled_runtime)):
            raise ValueError("The staged Kujo executable depends on libraries outside macOS.")
        if command(bundled_runtime, "--version") != "kujo 1.10.0":
            raise ValueError("Citadel requires the Kujo 1.10.0 runtime.")

        workstation_inventory = copy_workstation_sources(workstation)
        bundled_native = [Path(shutil.copy2(binary, workstation / ".build" / binary.name)) for binary in native]
        libraries, ocr_reused = bundle_dependencies(zip(native, bundled_native), frameworks)
        native_versions = verify_native_versions(libraries, frameworks)
        notice_hashes = {"kujo": runtime_digest, **libraries}
        if with_ocr:
            notice_hashes["eng.traineddata"] = embedded_ocr_model_sha256(bundled_native[1], architecture)
        third_party_notices = bundle_notices(notices, notice_hashes, resources)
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
        files = [path for path in sorted(contents.rglob("*")) if path.is_file()]
        manifest = {
            "version": version.group(1) + (version.group(2) or ""), "architecture": architecture, "runtime": "kujo 1.10.0",
            "libraries": sorted(libraries),
            "native_versions": native_versions,
            "source_dependency_sha256": notice_hashes,
            "third_party_notices": third_party_notices,
            "workstation_inventory_sha256": workstation_inventory,
            "sha256": {path.relative_to(contents).as_posix(): digest(path) for path in files},
            "file_modes": {path.relative_to(contents).as_posix(): stat.S_IMODE(path.stat().st_mode)
                           for path in files},
        }
        if with_ocr:
            manifest["ocr_model_sha256"] = notice_hashes["eng.traineddata"]
            manifest["ocr_shared_libraries"] = ocr_reused
        (resources / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        publish(candidate, destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=REPO / ".build/Citadel.app")
    parser.add_argument("--runtime", type=Path, default=shutil.which("kujo"))
    parser.add_argument("--runtime-sha256", type=str.lower, metavar="SHA256",
                        help="Require the supplied SHA-256 of the Kujo executable before running it.")
    parser.add_argument("--with-ocr", action="store_true", help="Include the locally built optional OCR worker.")
    parser.add_argument("--notices", type=Path, help="Embed a binary-bound third-party notice manifest and its files.")
    args = parser.parse_args()
    if args.runtime_sha256 is not None and not re.fullmatch(r"[0-9a-f]{64}", args.runtime_sha256):
        parser.error("--runtime-sha256 requires 64 hexadecimal digits")
    destination = args.output.expanduser().absolute()
    if platform.system() != "Darwin" or destination.suffix != ".app":
        parser.error("provide a macOS .app output path")
    if not args.runtime or not destination.parent.is_dir() or destination.exists() or destination.is_symlink():
        parser.error("provide an installed Kujo runtime and a new .app path inside an existing directory")
    try:
        print(package(destination, Path(args.runtime).resolve(strict=True), args.with_ocr, args.notices,
                      runtime_sha256=args.runtime_sha256))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
