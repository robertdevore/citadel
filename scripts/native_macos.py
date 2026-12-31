"""Relocate and verify Citadel native dependencies on macOS."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess

SYSTEM_PREFIXES = ("/System/Library/", "/usr/lib/")
NATIVE_VERSION_FLOORS = {
    "libarchive": ("archive_version_string", "libarchive ", (3, 8, 11)),
    "libsodium": ("sodium_version_string", "", (1, 0, 21)),
    "liblzma": ("lzma_version_string", "", (5, 8, 4)),
}
OCR_SHARED_LIBRARIES = {"libarchive.13.dylib", "liblzma.5.dylib"}

# Verified Intel build from kujolang/kujo a801346e. Bind the source documents
# to that executable even when the staging kit declares the correct binary.
INTEL_RUNTIME = "2ec51904924f716a2c5acd84fa73496f1797ecbfc56570be34fffe6b9aacb17c"
INTEL_NOTICES = {
    "Cargo.lock": "067ef7cd0ffbb1dd48544301e67759606ce1d65f55354f86178ae80fc52d74bb",
    "LICENSE": "4b6449939f8dce26dc5fb87756740a5977da9085517af127d9e634e6a6492506",
    "THIRD_PARTY_NOTICES.md": "2b349935c65d1427fb1f7ade10be3245237b319039e742feaa315de322cb23fd",
}


def verify_runtime_notices(resources, runtime_digest):
    if runtime_digest != INTEL_RUNTIME:
        return
    for name, expected in INTEL_NOTICES.items():
        file = resources / "Notices/kujo" / name
        if not file.is_file() or file.is_symlink() or digest(file) != expected:
            raise ValueError(f"Kujo notice differs from the patched Intel build source: {name}")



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


def verify_bundle(bundle, manifest_sha256):
    if not re.fullmatch(r"[0-9a-f]{64}", manifest_sha256):
        raise ValueError("Provide a trusted 64-digit SHA-256 for the package manifest.")
    if bundle.suffix != ".app" or bundle.is_symlink() or not bundle.is_dir():
        raise ValueError("Provide a regular .app bundle directory.")
    contents = bundle / "Contents"
    if set(bundle.iterdir()) != {contents}:
        raise ValueError("The package must contain only its Contents directory.")
    resources = contents / "Resources"
    manifest = resources / "manifest.json"
    if any(path.is_symlink() for path in (contents, resources, manifest)) or not manifest.is_file():
        raise ValueError("The package manifest must be a regular file under Contents/Resources.")
    manifest_bytes = manifest.read_bytes()
    if hashlib.sha256(manifest_bytes).hexdigest() != manifest_sha256:
        raise ValueError("The package manifest does not match the trusted SHA-256.")
    metadata = json.loads(manifest_bytes)
    expected = metadata.get("sha256") if isinstance(metadata, dict) else None
    if not isinstance(expected, dict) or not expected:
        raise ValueError("The package manifest has no file inventory.")
    modes = metadata.get("file_modes")
    if "file_modes" in metadata and (not isinstance(modes, dict) or modes.keys() != expected.keys()
                                    or any(type(mode) is not int or not 0 <= mode <= 0o7777
                                           for mode in modes.values())):
        raise ValueError("The package manifest file modes do not match its inventory.")

    def on_error(error):
        raise error

    found = set()
    for root, directories, files in os.walk(contents, onerror=on_error):
        directory = Path(root)
        for name in directories + files:
            path = directory / name
            if path.is_symlink():
                raise ValueError(f"Unexpected symlink in package: {path.relative_to(contents)}")
        for name in files:
            path = directory / name
            if path == manifest:
                continue
            relative = path.relative_to(contents).as_posix()
            if relative not in expected or not path.is_file():
                raise ValueError(f"Unexpected file in package: {relative}")
            if modes is not None and stat.S_IMODE(path.stat().st_mode) != modes[relative]:
                raise ValueError(f"Package file differs from its permissions: {relative}")
            if digest(path) != expected[relative]:
                raise ValueError(f"Package file differs from its checksum: {relative}")
            found.add(relative)
    if found != expected.keys():
        missing = sorted(expected.keys() - found)
        raise ValueError(f"Package is missing an inventoried file: {missing[0]}")
    return len(found)


def bundle_dependencies(binaries, frameworks):
    copies = {}
    source_hashes = {}
    reused = set()
    modified = set()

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
                modified.add(target)
            if binary is not None:
                relative = os.path.relpath(target, binary.parent)
                command("/usr/bin/install_name_tool", "-change", name, "@loader_path/" + relative, binary)
                modified.add(binary)

    for source, binary in binaries:
        relocate(source, binary, ocr=source.name == "citadel-ocr-worker")
    # Relocation changes bytes covered by the arm64 signatures.
    for binary in sorted(modified):
        if "arm64" in command("/usr/bin/lipo", "-archs", binary).split():
            command("/usr/bin/codesign", "--force", "--sign", "-", "--timestamp=none", binary)
            command("/usr/bin/codesign", "--verify", "--strict", binary)
    return source_hashes, sorted(reused)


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
