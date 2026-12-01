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
NATIVE_VERSION_FLOORS = {
    "libarchive": ("archive_version_string", "libarchive ", (3, 8, 11)),
    "libsodium": ("sodium_version_string", "", (1, 0, 21)),
    "liblzma": ("lzma_version_string", "", (5, 8, 4)),
}
OCR_SHARED_LIBRARIES = {"libarchive.13.dylib", "liblzma.5.dylib"}


def command(*args):
    return subprocess.check_output(args, text=True, timeout=45).strip()


def install_names(binary):
    lines = command("/usr/bin/otool", "-L", binary).splitlines()
    return [line.split(" (compatibility version", 1)[0].strip() for line in lines if line.startswith("\t")]


def loader_path(value, source):
    if value.startswith("@loader_path/"):
        return source.parent / value.removeprefix("@loader_path/")
    return Path(value)


def native_dependency(name, source):
    candidates = [loader_path(name, source)]
    if name.startswith("@rpath/"):
        load_commands = command("/usr/bin/otool", "-l", source)
        rpaths = re.findall(r"\bcmd LC_RPATH\n\s*cmdsize \d+\n\s*path (.*?) \(offset \d+\)", load_commands)
        candidates = [loader_path(path, source) / name.removeprefix("@rpath/") for path in rpaths]
    for candidate in candidates:
        if candidate.is_absolute() and candidate.is_file():
            return candidate
    raise ValueError(f"Unsupported native install name: {name} ({source.name})")


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            result.update(block)
    return result.hexdigest()


def bundle_dependencies(binaries, frameworks):
    copies = {}
    source_hashes = {}
    reused = set()

    def interface_versions(path):
        identity = command("/usr/bin/otool", "-L", path).splitlines()[1]
        match = re.search(r"\(compatibility version ([0-9.]+), current version ([0-9.]+)\)$", identity)
        if not match:
            raise ValueError(f"Unable to inspect the native interface for {path.name}.")
        return tuple(tuple(map(int, item.split("."))) for item in match.groups())

    def relocate(source, binary, identity=None, ocr=False):
        for name in install_names(source):
            if name == identity or name.startswith(SYSTEM_PREFIXES):
                continue
            original = native_dependency(name, source)
            target = frameworks / original.name
            resolved = original.resolve(strict=True)
            if target.name in copies:
                if copies[target.name] != resolved:
                    if not ocr or target.name not in OCR_SHARED_LIBRARIES:
                        raise ValueError(f"Native dependency name collision: {target.name}")
                    actual_abi, actual_version = interface_versions(copies[target.name])
                    requested_abi, requested_version = interface_versions(resolved)
                    if actual_abi != requested_abi or actual_version < requested_version:
                        raise ValueError(f"Incompatible shared OCR dependency: {target.name}")
                    reused.add(target.name)
            else:
                copies[target.name] = resolved
                install_id = command("/usr/bin/otool", "-D", original).splitlines()[1]
                shutil.copyfile(resolved, target)
                source_hashes[target.name] = digest(target)
                target.chmod(0o644)
                relocate(original, target, install_id, ocr)
                command("/usr/bin/install_name_tool", "-id", "@loader_path/" + target.name, target)
            relative = os.path.relpath(target, binary.parent)
            command("/usr/bin/install_name_tool", "-change", name, "@loader_path/" + relative, binary)

    for source, binary in binaries:
        relocate(source, binary, ocr=source.name == "citadel-ocr-worker")
    return source_hashes, sorted(reused)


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


def verify_native_versions(libraries, frameworks):
    versions = {}
    for component, (symbol, prefix, minimum) in NATIVE_VERSION_FLOORS.items():
        matches = [name for name in libraries if name.startswith(component + ".")]
        if not matches and component == "liblzma":
            continue
        if len(matches) != 1:
            raise ValueError(f"Expected one bundled {component} library.")
        name = matches[0]
        version_function = getattr(ctypes.CDLL(str(frameworks / name)), symbol, None)
        if version_function is None:
            raise ValueError(f"Unable to inspect the bundled {component} version.")
        version_function.argtypes = []
        version_function.restype = ctypes.c_char_p
        value = version_function()
        version = value.decode("ascii").removeprefix(prefix) if value else ""
        parsed = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-stable)?", version)
        if not parsed or tuple(map(int, parsed.groups())) < minimum:
            required = ".".join(map(str, minimum))
            raise ValueError(f"Bundled {component} {required} or newer is required. Found {version!r}.")
        versions[name] = version
    return versions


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
    return records


def package(destination, runtime, with_ocr, notices=None):
    host = REPO / ".build/citadel-host"
    if not host.is_file():
        raise ValueError("Run ./scripts/build before packaging Citadel.")
    ocr = REPO / ".build/citadel-ocr-worker"
    if with_ocr and not ocr.is_file():
        raise ValueError("Run ./scripts/build-ocr before packaging with OCR.")
    native = [host, ocr] if with_ocr else [host]
    if command(runtime, "--version") != "kujo 1.10.0":
        raise ValueError("Citadel requires the Kujo 1.10.0 runtime.")
    if any(not name.startswith(SYSTEM_PREFIXES) for name in install_names(runtime)):
        raise ValueError("The selected Kujo executable depends on libraries outside macOS.")
    architecture = platform.machine()
    for binary in [*native, runtime]:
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
        (workstation / "scripts").mkdir()
        shutil.copy2(REPO / "scripts" / "relay-mailbox-client.py", workstation / "scripts" / "relay-mailbox-client.py")
        (workstation / "deploy").mkdir()
        shutil.copy2(REPO / "deploy" / "relay.Caddyfile", workstation / "deploy" / "relay.Caddyfile")
        bundled_native = [Path(shutil.copy2(binary, workstation / ".build" / binary.name)) for binary in native]
        command("/bin/cp", "-c", "-p", runtime, bin_dir / "kujo")
        libraries, ocr_reused = bundle_dependencies(zip(native, bundled_native), frameworks)
        native_versions = verify_native_versions(libraries, frameworks)
        notice_hashes = {"kujo": digest(bin_dir / "kujo"), **libraries}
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
        manifest = {
            "version": version.group(1), "architecture": architecture, "runtime": "kujo 1.10.0",
            "libraries": sorted(libraries),
            "native_versions": native_versions,
            "source_dependency_sha256": notice_hashes,
            "third_party_notices": third_party_notices,
            "sha256": {path.relative_to(contents).as_posix(): digest(path)
                       for path in sorted(contents.rglob("*")) if path.is_file()},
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
    parser.add_argument("--with-ocr", action="store_true", help="Include the locally built optional OCR worker.")
    parser.add_argument("--notices", type=Path, help="Embed a binary-bound third-party notice manifest and its files.")
    args = parser.parse_args()
    destination = args.output.expanduser().absolute()
    if platform.system() != "Darwin" or destination.suffix != ".app":
        parser.error("provide a macOS .app output path")
    if not args.runtime or not destination.parent.is_dir() or destination.exists() or destination.is_symlink():
        parser.error("provide an installed Kujo runtime and a new .app path inside an existing directory")
    try:
        print(package(destination, Path(args.runtime).resolve(strict=True), args.with_ocr, args.notices))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
