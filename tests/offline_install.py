"""Rehearse an Intel macOS source install and packaged backup restore with networking denied."""
import argparse
import errno
import gzip
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
from native_macos import digest, verify_bundle

NO_NETWORK = "(version 1)(allow default)(deny network*)"
LOCALHOST_NETWORK = ('(allow network-bind (local ip "localhost:*"))'
                     '(allow network-inbound (local ip "localhost:*"))'
                     '(allow network-outbound (remote ip "localhost:*"))')
PASSPHRASE = "Synthetic offline installation rehearsal"
MARKER = "Offline candidate source text amberharbor."


def git(*args):
    return subprocess.check_output(["git", *args], cwd=REPO, timeout=30)


def command(args, cwd, environment, payload=None, profile=NO_NETWORK):
    return subprocess.run(["/usr/bin/sandbox-exec", "-p", profile, *map(str, args)], cwd=cwd, env=environment, input=payload,
                          capture_output=True, text=True, check=True, timeout=90)


def archive(revision):
    return gzip.compress(git("archive", "--format=tar", "--prefix=citadel/", revision), mtime=0)


def extract(data, destination, revision):
    tracked = set(git("ls-tree", "-rz", "--name-only", revision).decode().strip("\x00").split("\x00"))
    destination.mkdir(mode=0o700)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as stream:
        paths = set()
        for entry in stream.getmembers():
            path = PurePosixPath(entry.name)
            if not path.parts or path.parts[0] != "citadel" or ".." in path.parts:
                raise ValueError("source archive path is outside the checkout")
            if entry.isfile():
                relative = PurePosixPath(*path.parts[1:]).as_posix()
                if relative in paths:
                    raise ValueError("duplicate archive entry")
                paths.add(relative)
            elif not entry.isdir():
                raise ValueError("source archive contains a special entry")
        if paths != tracked:
            raise ValueError("source archive differs from the tracked tree")
        stream.extractall(destination)
    return destination / "citadel"


def environment(home, tools, temp):
    home.mkdir(mode=0o700)
    return {"HOME": str(home), "PATH": tools, "TMPDIR": str(temp), "LANG": "en_US.UTF-8"}


def assert_network_denied(root, env, profile=NO_NETWORK):
    script = ("import socket,sys; s=socket.socket(); "
              "print(s.connect_ex(('127.0.0.1',int(sys.argv[1]))))")
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        address = server.getsockname()
        with socket.create_connection(address, timeout=2), server.accept()[0]:
            pass
        denied = command([Path(sys.executable).resolve(), "-c", script, address[1]], root, env, profile=profile)
        assert int(denied.stdout) in {errno.EACCES, errno.EPERM}, denied.stdout


def verify_packaged_desktop(contents, home, env, install_profile):
    desktop_profile = install_profile + LOCALHOST_NETWORK
    # UDP connect checks the destination policy without sending a datagram.
    probe = ("import socket; "
             "s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); "
             "print(s.connect_ex(('192.0.2.1',9)))")
    denied = command([Path(sys.executable).resolve(), "-c", probe], home, env, profile=desktop_profile)
    assert int(denied.stdout) in {errno.EACCES, errno.EPERM}, denied.stdout
    desktop = command([contents / "MacOS/Citadel", "--verify"], home, env, profile=desktop_profile)
    result = json.loads(desktop.stdout)
    assert result["webview_loaded"] and result["listener_group_isolated"]
    assert result["protected_state_discarded"] and result["listener_stopped"]
    with socket.socket() as client:
        client.settimeout(2)
        assert client.connect_ex(("127.0.0.1", result["port"])) == errno.ECONNREFUSED
    return {"desktop_webview_authenticated": True, "sandbox_remote_udp_connect_denied": True,
            "desktop_listener_closed": True, "desktop_state_discarded": True}


def operations(launcher, cwd, env, profile=NO_NETWORK, *, initialize=True):
    def request(operation, *, success=True, **fields):
        payload = json.dumps({"operation": operation, "passphrase": PASSPHRASE, **fields}) + "\n"
        try:
            output = command([launcher, "request"], cwd, env, payload, profile).stdout
            assert success, f"{operation} unexpectedly succeeded"
        except subprocess.CalledProcessError as error:
            if success:
                raise
            output = error.stdout
        response = json.loads(output)
        assert response["ok"] == success, (operation, response)
        if not success:
            return None
        return response["result"]

    command([launcher, "doctor"], cwd, env, profile=profile)
    if initialize:
        command([launcher, "init"], cwd, env, profile=profile)
        command([launcher, "offline", "on"], cwd, env, profile=profile)
        assert request("protection-status")["offline"]
        assert stat.S_IMODE((Path(env["HOME"]) / ".citadel").stat().st_mode) == 0o700
    return request


def rehearse(candidate, previous, root, native_prefix=None, prior_native_prefix=None, notices=None,
             *, legacy_v1=False, runtime_sha256=None):
    runtime = shutil.which("kujo")
    pkg_config = shutil.which("pkg-config")
    if not runtime or not pkg_config:
        raise ValueError("stage Kujo 1.10.0 and pkg-config before running this fixture")
    runtime_path = Path(runtime).resolve(strict=True)
    source_runtime = Path(runtime)
    if runtime_sha256 is not None:
        staging = root / "verified-runtime"
        staging.mkdir(mode=0o700)
        source_runtime = staging / "kujo"
        shutil.copy2(runtime_path, source_runtime)
        if digest(source_runtime) != runtime_sha256:
            raise ValueError("The Kujo executable on PATH does not match the trusted SHA-256.")
    tools = os.pathsep.join(dict.fromkeys([str(source_runtime.parent), str(Path(pkg_config).parent),
                                          "/usr/bin", "/bin", "/usr/sbin", "/sbin"]))
    source_data = archive(candidate)
    assert source_data == archive(candidate), "candidate archives differ"
    candidate_source = extract(source_data, root / "candidate-source", candidate)
    prior_source = extract(archive(previous), root / "previous-source", previous)
    prior_env = environment(root / "prior-user", tools, root)
    candidate_env = environment(root / "candidate-source-user", tools, root)
    for env, prefix in ((prior_env, prior_native_prefix), (candidate_env, native_prefix)):
        if prefix is not None:
            env["PKG_CONFIG_PATH"] = str(prefix / "lib/pkgconfig")
    assert_network_denied(root, prior_env)
    for source, env in ((prior_source, prior_env), (candidate_source, candidate_env)):
        command([source / "scripts/build"], source, env)
    candidate_request = operations(candidate_source / "citadel", candidate_source, candidate_env)
    assert candidate_request("vault-list")["vaults"] == []
    prior = operations(prior_source / "citadel", prior_source, prior_env, initialize=not legacy_v1)
    vault = prior("vault-create", name="Synthetic upgrade vault")["vault"]
    scope = prior("compartment-create", vault=vault, name="Synthetic research", classification=1)["id"]
    document = prior("import-text", vault=vault, compartment=scope, title="Preserved fixture", source=MARKER)
    prior_envelope = Path(prior_env["HOME"]) / ".citadel" / vault / "vault.json"
    if legacy_v1:
        assert stat.S_IMODE(prior_envelope.parent.parent.stat().st_mode) == 0o700
        prior_bytes = prior_envelope.read_bytes()
        assert json.loads(prior_bytes)["version"] == 1, "expected a legacy v1 vault"
        checkpoint = prior("ledger-checkpoint", vault=vault)
        trust = {"checkpoint": checkpoint, "trusted_public_key": checkpoint["public_key"]}
        identity = prior("courier-identity", vault=vault)
    backup = root / "encrypted-backup"
    backup.mkdir(mode=0o700)
    prior("backup-create", vault=vault, destination=str(backup))
    prior("backup-verify", vault=vault, source=str(backup))
    assert all(MARKER.encode() not in path.read_bytes() for path in backup.rglob("*") if path.is_file())

    staged_app = root / "Citadel.app"
    packager = [sys.executable, candidate_source / "scripts/package-macos.py"]
    package_args = [*packager, "--output", staged_app]
    if runtime_sha256 is not None:
        sentinel = root / "unapproved-runtime"
        marker = root / "unapproved-runtime-executed"
        sentinel.write_text(f"#!/bin/sh\nprintf executed > {shlex.quote(str(marker))}\n")
        sentinel.chmod(0o700)
        rejected_app = root / "Rejected.app"
        try:
            command([*packager, "--output", rejected_app, "--runtime", sentinel,
                     "--runtime-sha256", runtime_sha256], candidate_source, candidate_env)
        except subprocess.CalledProcessError as error:
            assert "does not match the expected SHA-256" in error.stderr, error.stderr
        else:
            raise AssertionError("packager accepted a runtime with a different digest")
        assert not marker.exists() and not rejected_app.exists()
        package_args.extend(("--runtime-sha256", runtime_sha256))
    if notices is not None:
        package_args.extend(("--notices", notices))
    command(package_args, candidate_source, candidate_env)
    installed_home = root / "Clean Install User"
    contents = installed_home / "Applications/Citadel.app/Contents"
    install_path = f"{contents / 'Resources/bin'}:/usr/bin:/bin:/usr/sbin:/sbin"
    installed_env = environment(installed_home, install_path, root)
    contents.parent.parent.mkdir(mode=0o700)
    shutil.copytree(staged_app, contents.parent)
    staged_manifest = staged_app / "Contents/Resources/manifest.json"
    manifest_digest = hashlib.sha256(staged_manifest.read_bytes()).hexdigest()
    manifest_files = verify_bundle(contents.parent, manifest_digest)
    package_manifest = json.loads((contents / "Resources/manifest.json").read_text())
    runtime_pin = {}
    if runtime_sha256 is not None:
        runtime_file = contents / "Resources/bin/kujo"
        assert hashlib.sha256(runtime_file.read_bytes()).hexdigest() == runtime_sha256
        assert package_manifest["sha256"]["Resources/bin/kujo"] == runtime_sha256
        assert package_manifest["source_dependency_sha256"]["kujo"] == runtime_sha256
        runtime_pin = {"runtime_pin": {"expected_sha256": runtime_sha256,
                                      "source_runtime_verified_before_execution": True,
                                      "source_runtime_staged_privately": True,
                                      "installed_runtime_verified": True,
                                      "mismatched_runtime_rejected_before_execution": True}}
    notice_records = package_manifest.get("third_party_notices", {})
    if notices is not None:
        assert set(notice_records) == set(package_manifest["libraries"]) | {"kujo"}
        assert all(path in package_manifest["sha256"] for entry in notice_records.values() for path in entry["files"])
    info = contents / "Info.plist"
    info.write_bytes(info.read_bytes() + b"\n")
    try:
        verify_bundle(contents.parent, manifest_digest)
    except ValueError as error:
        assert "differs from its checksum" in str(error)
        shutil.copy2(staged_app / "Contents/Info.plist", info)
    else:
        raise AssertionError("package verification accepted a changed file")
    info.unlink()
    info.symlink_to(staged_app / "Contents/Info.plist")
    try:
        verify_bundle(contents.parent, manifest_digest)
    except ValueError as error:
        assert "Unexpected symlink" in str(error)
        info.unlink()
        shutil.copy2(staged_app / "Contents/Info.plist", info)
    else:
        raise AssertionError("package verification accepted a same-content symlink")
    if "file_modes" in package_manifest:
        executable = contents / "Resources/bin/kujo"
        mode = stat.S_IMODE(executable.stat().st_mode)
        executable.chmod(mode ^ stat.S_IXUSR)
        try:
            verify_bundle(contents.parent, manifest_digest)
        except ValueError as error:
            assert "differs from its permissions" in str(error)
        else:
            raise AssertionError("package verification accepted altered executable permissions")
        finally:
            executable.chmod(mode)
    assert verify_bundle(contents.parent, manifest_digest) == manifest_files
    denied_roots = ("/usr/local", "/opt/homebrew", str(candidate_source), str(prior_source))
    supplied_prefixes = tuple(dict.fromkeys(
        prefix for prefix in (native_prefix, prior_native_prefix) if prefix is not None
    ))
    denied_roots += tuple(str(prefix) for prefix in supplied_prefixes)
    if notices is not None:
        denied_roots += (str(notices.parent),)
    install_profile = NO_NETWORK + "".join(f"(deny file-read* (subpath {json.dumps(path)}))"
                                            for path in denied_roots)
    denied_runtimes = dict.fromkeys((runtime_path, source_runtime.resolve(strict=True)))
    install_profile += "".join(f"(deny file-read* (literal {json.dumps(str(path))}))" for path in denied_runtimes)
    assert_network_denied(installed_home, installed_env, install_profile)
    # An actual read may be denied even when a platform access check reports permission bits.
    probe = "import sys\ntry:\n open(sys.argv[1], 'rb').close()\nexcept OSError as e:\n print(e.errno)"
    for path in denied_runtimes:
        assert path.is_file()
        denied = command([Path(sys.executable).resolve(), "-c", probe, path], installed_home, installed_env,
                         profile=install_profile)
        assert denied.stdout.strip() in {str(errno.EPERM), str(errno.EACCES)}, denied.stdout
    denied_inputs = [prefix / "lib/pkgconfig/libarchive.pc" for prefix in supplied_prefixes]
    if notices is not None:
        denied_inputs.append(notices)
    for path in denied_inputs:
        probe_result = command([Path(sys.executable).resolve(), "-c", probe, path], installed_home,
                               installed_env, profile=install_profile)
        assert probe_result.stdout.strip() in {str(errno.EPERM), str(errno.EACCES)}, probe_result.stdout
    bundled_version = command([contents / "Resources/bin/kujo", "--version"], installed_home, installed_env,
                              profile=install_profile).stdout
    assert bundled_version.strip() == "kujo 1.10.0"
    installed = operations(contents / "Resources/workstation/citadel", installed_home, installed_env, install_profile)
    assert installed("vault-list")["vaults"] == []
    if legacy_v1:
        checked = installed("backup-verify", vault=vault, source=str(backup), **trust)
        assert checked["backup_format"] == "legacy-unmanifested"
        assert checked["vault_format"] == 1 and checked["anchor"]["verified"]
        installed("backup-restore", vault=vault, source=str(backup), **trust)
    else:
        installed("backup-restore", vault=vault, source=str(backup))
    installed("backup-restore", vault=vault, source=str(backup), success=False)
    restored = installed("inspect", vault=vault, compartment=scope, id=document["id"])
    assert restored["body"] == MARKER and restored["object"]["sha256"] == document["object"]["sha256"]
    hits = installed("search", vault=vault, compartment=scope, query="amberharbor")["hits"]
    assert [hit["id"] for hit in hits] == [document["id"]]
    assert installed("storage-validate", vault=vault)["objects_verified"] == 1
    assert installed("activity-verify", vault=vault)["verified"]
    assert installed("protection-status")["offline"]
    active_auth = {"vault": vault}
    legacy = {}
    if legacy_v1:
        envelope = installed_home / ".citadel" / vault / "vault.json"
        assert json.loads(envelope.read_bytes())["version"] == 1
        assert installed("courier-identity", vault=vault) == identity
        replacement = "Synthetic replacement credential after upgrade"
        rotation = installed("vault-rotate-key", vault=vault, confirmed=True, new_passphrase=replacement)
        assert rotation["key_generation"] == 2 and not rotation["retirement_pending"]
        assert json.loads(envelope.read_bytes())["version"] == 2
        installed("vault-info", vault=vault, success=False)
        new_auth = {"vault": vault, "passphrase": replacement}
        active_auth = new_auth
        check = installed("verify", **new_auth, **trust)
        assert check["objects_verified"] == 1 and check["anchor"]["verified"]
        assert installed("courier-identity", **new_auth) == identity
        migrated = installed("inspect", **new_auth, compartment=scope, id=document["id"])
        assert migrated["body"] == MARKER and migrated["object"]["sha256"] == document["object"]["sha256"]
        hits = installed("search", **new_auth, compartment=scope, mode="full-text", query="text amberharbor")["hits"]
        assert [hit["id"] for hit in hits] == [document["id"]]
        assert installed("backup-verify", vault=vault, source=str(backup), **trust)["anchor"]["verified"]
        assert prior_envelope.read_bytes() == prior_bytes
        legacy = {"legacy_v1_migration": {"backup_format": checked["backup_format"],
                                         "restored_vault_format": 1, "rotated_vault_format": 2,
                                         "previous_checkpoint_and_courier_identity_preserved": True,
                                         "old_credential_rejected_for_rotated_copy": True,
                                         "offline_source_and_full_text_search_verified_after_rotation": True,
                                         "prior_catalog_unchanged": True}}
    assert prior("inspect", vault=vault, compartment=scope, id=document["id"])["body"] == MARKER

    vault_home = installed_home / ".citadel"

    def vault_inventory():
        return {path.relative_to(vault_home): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in vault_home.rglob("*") if path.is_file()}

    before_removal = vault_inventory()
    discarded = installed_home / ".Trash" / contents.parent.name
    discarded.parent.mkdir(mode=0o700)
    contents.parent.rename(discarded)
    assert not contents.parent.exists() and vault_inventory() == before_removal
    shutil.copytree(staged_app, contents.parent)
    assert verify_bundle(contents.parent, manifest_digest) == manifest_files
    assert vault_inventory() == before_removal
    reinstalled = operations(contents / "Resources/workstation/citadel", installed_home, installed_env,
                             install_profile, initialize=False)
    recovered = reinstalled("inspect", **active_auth, compartment=scope, id=document["id"])
    assert recovered["body"] == MARKER and recovered["object"]["sha256"] == document["object"]["sha256"]
    assert reinstalled("activity-verify", **active_auth)["verified"]
    assert reinstalled("protection-status")["offline"]
    desktop = verify_packaged_desktop(contents, installed_home, installed_env, install_profile)
    assert vault_inventory() == before_removal
    return {
        "schema": "citadel-offline-installer-verification/v1",
        "candidate_commit": candidate,
        "previous_commit": previous,
        "system": platform.machine(),
        "macos_version": platform.mac_ver()[0],
        "macos_build": subprocess.check_output(["/usr/bin/sw_vers", "-buildVersion"], text=True).strip(),
        "runtime": bundled_version.strip(),
        "archive_sha256": hashlib.sha256(source_data).hexdigest(),
        "archive_identical_on_repeat": True,
        "source_archives_matched_git_tree": True,
        "source_builds_without_process_network": True,
        "offline_package_manifest_sha256": manifest_digest,
        "offline_package_files_verified": manifest_files,
        "tampered_bundle_file_rejected": True,
        "offline_network_probe": "A reachable IPv4 loopback socket was denied to both sandboxed environments.",
        "packaged_path": "Clean Install User/Applications/Citadel.app",
        "packaged_cli_uses_bundled_runtime": True,
        "packaged_developer_dependency_roots_denied": list(denied_roots[:2]),
        "packaged_supplied_native_prefix_denied": native_prefix is not None,
        "packaged_notice_source_denied": notices is not None,
        "packaged_notice_components_verified": len(notice_records),
        "restored_originals_verified": 1,
        "existing_restore_destination_rejected": True,
        "restored_ledger_search_and_offline_verified": True,
        "prior_vault_preserved": True,
        "desktop_removal_rehearsal": {"vault_files_preserved": len(before_removal),
                                      "reinstalled_bundle_verified": True,
                                      "original_ledger_and_offline_verified": True},
        "desktop_install_loopback": desktop,
        **legacy,
        **runtime_pin,
        "limits": ["Same Intel macOS host with preinstalled staging dependencies.",
                   "Headless processes ran with network access denied. The desktop process used the localhost sandbox exception.",
                   "Physical isolation, signing and notarization remain unverified."]
    }


def main():
    if not __debug__ or platform.system() != "Darwin" or platform.machine() != "x86_64":
        raise SystemExit("Run on Intel macOS with Python assertions enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", default="HEAD")
    parser.add_argument("--previous", required=True)
    parser.add_argument("--native-prefix", type=Path, default=os.environ.get("CITADEL_OFFLINE_NATIVE_PREFIX") or None,
                        help="Use a staged dependency prefix for the candidate.")
    parser.add_argument("--previous-native-prefix", type=Path,
                        default=os.environ.get("CITADEL_OFFLINE_PREVIOUS_NATIVE_PREFIX") or None,
                        help="Use a separate prefix for the previous build.")
    parser.add_argument("--runtime-sha256", type=str.lower,
                        default=os.environ.get("CITADEL_OFFLINE_RUNTIME_SHA256") or None,
                        help="Verify the packaged Kujo executable against this independently obtained digest.")
    parser.add_argument("--legacy-v1", action="store_true",
                        help="Restore a v1 unmanifested backup and verify migration during packaged root rotation.")
    parser.add_argument("--notices", type=Path, default=os.environ.get("CITADEL_OFFLINE_NOTICES") or None,
                        help="Embed this notice manifest in the candidate package.")
    args = parser.parse_args()
    if args.runtime_sha256 is not None and not re.fullmatch(r"[0-9a-f]{64}", args.runtime_sha256):
        parser.error("--runtime-sha256 requires 64 hexadecimal digits")
    candidate = git("rev-parse", "--verify", "--end-of-options", args.candidate + "^{commit}").decode().strip()
    previous = git("rev-parse", "--verify", "--end-of-options", args.previous + "^{commit}").decode().strip()
    if previous == candidate:
        parser.error("provide two distinct commits")
    native_prefix = args.native_prefix.resolve() if args.native_prefix else None
    prior_native_prefix = args.previous_native_prefix.resolve() if args.previous_native_prefix else None
    for prefix in (native_prefix, prior_native_prefix):
        if prefix is None:
            continue
        for library in ("libarchive", "libsodium"):
            if not (prefix / "lib/pkgconfig" / (library + ".pc")).is_file():
                parser.error(f"staged native prefix lacks {library} pkg-config metadata")
    try:
        with tempfile.TemporaryDirectory(prefix="citadel-install-") as root:
            notices = args.notices.resolve(strict=True) if args.notices else None
            print(json.dumps(rehearse(candidate, previous, Path(root).resolve(), native_prefix, prior_native_prefix,
                                      notices, legacy_v1=args.legacy_v1, runtime_sha256=args.runtime_sha256),
                             indent=2))
    except ValueError as error:
        raise SystemExit(str(error)) from None
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"Offline fixture command failed ({error.returncode}): {error.stderr}") from None


if __name__ == "__main__":
    main()
