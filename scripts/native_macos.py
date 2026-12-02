"""Relocate and verify Citadel native dependencies on macOS."""
import ctypes
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess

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
