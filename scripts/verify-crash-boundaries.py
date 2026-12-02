#!/usr/bin/env python3
"""Terminate disposable Citadel processes at real macOS publication calls."""
import argparse
import http.client
import json
import os
from pathlib import Path
import platform
import select
import shutil
import signal
import socket
import stat
import subprocess
import tempfile
import time

from benchmark import PASSWORD, REPO, invoke

ORIGINAL = "Synthetic crash-check original xh7"
INTERRUPTED = "Synthetic interrupted original qw5"
BOUNDARY_MARKER = "citadel crash boundary reached "
CREDENTIAL_OPERATIONS = {"rewrap": "vault.rewrap", "recovery-reset": "recovery-reset"}
OPERATIONS = ("import", "rotation", "vault-rotation", *CREDENTIAL_OPERATIONS, "backup", "replica",
              "restore", "export", "lockdown")
CATALOG_RENAME = {"rename", "renameat"}
RESTORE_CATALOG_CHECK = "restore-catalog-check"
VAULT_RETIREMENT_CHECK = "vault-retirement-check"


def fixture_process(home, library, target, edge, resume_after_stop=False):
    runtime = shutil.which("kujo")
    if not runtime or subprocess.check_output([runtime, "--version"], text=True).strip() != "kujo 1.10.0":
        raise RuntimeError("Kujo 1.10.0 is required")
    # The system shell strips DYLD_* on macOS. Invoke the same native launcher and VM directly.
    command = [REPO / ".build/citadel-host", runtime, "run", "--isolated-imports", "--untrusted",
               "--allow-fs-read", "--allow-fs-write", "--allow-fs-delete", "--allow-env-read",
               "--allow-clock", "--allow-random", "--scheduler-no-timeout", REPO / "src/main.kujo",
               "--", "request"]
    env = {**os.environ, "CITADEL_HOME": str(home), "CITADEL_INSTALL": str(REPO),
           "DYLD_INSERT_LIBRARIES": str(library), "CITADEL_TEST_CRASH_TARGET": target,
           "CITADEL_TEST_CRASH_EDGE": edge, "CITADEL_TEST_RESUME_AFTER_STOP": str(int(resume_after_stop))}
    return subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            start_new_session=True, env=env)


def crash_at(home, library, target, edge, operation, **fields):
    request = {"operation": operation, "passphrase": PASSWORD, **fields}
    with fixture_process(home, library, target, edge) as child:
        try:
            child.stdin.write((json.dumps(request) + "\n").encode())
            child.stdin.close()
            ready, _, _ = select.select([child.stderr], [], [], 35)
            marker = child.stderr.readline().decode(errors="replace").rstrip() if ready else ""
            syscalls = {
                "import-text": CATALOG_RENAME,
                "compartment-rotate-key": CATALOG_RENAME,
                "vault-rotate-key": CATALOG_RENAME if target == "vault.json" else {"unlinkat"},
                "rewrap": CATALOG_RENAME,
                "recovery-reset": CATALOG_RENAME,
                "lockdown": CATALOG_RENAME,
                "backup-create": {"renameatx_np"},
                "backup-restore": {"renameatx_np"},
                "backup-replicate": {"renameatx_np"},
                "export-original-approve": {"renamex_np"},
            }
            observed = marker.removeprefix(BOUNDARY_MARKER).split()
            assert marker.startswith(BOUNDARY_MARKER) and len(observed) == 2 and (
                observed[0] in syscalls[operation] and observed[1] == edge
            ), (operation, edge, "missing syscall observation", marker)
        finally:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait(timeout=8)
        assert child.returncode == -signal.SIGKILL and child.stdout.read() == b""
        return observed[0]


def fixture(root):
    home = root / "vaults"
    _, vault = invoke(home, "vault-create", name="Fictional crash matrix")
    _, scope = invoke(home, "compartment-create", **vault, name="Fictional originals", classification=0)
    access = {**vault, "compartment": scope["id"]}
    _, record = invoke(home, "import-text", **access, title="Prior original", source=ORIGINAL)
    return home, access, record["id"]


def verify_vault(home, access, originals, orphan_count=0):
    _, result = invoke(home, "verify", **access)
    assert result["objects_verified"] == originals, result
    assert len(result["unreferenced_ciphertext"]) == orphan_count, result
    return result


def import_case(root, library, edge):
    home, access, original = fixture(root)
    fields = {**access, "title": "Interrupted entry", "source": INTERRUPTED}
    catalog = home / access["vault"] / "vault.json"
    previous_catalog = catalog.read_bytes()
    syscall = crash_at(home, library, "vault.json", edge, "import-text", **fields)
    after = edge == "after"
    assert (catalog.read_bytes() != previous_catalog) == after
    info = verify_vault(home, access, 2 if after else 1, 0 if after else 1)
    _, prior = invoke(home, "evidence-verify", **access, id=original)
    assert prior["verified"]
    _, found = invoke(home, "search", **access, query=INTERRUPTED)
    assert len(found["hits"]) == int(after)
    if not after:
        orphan = home / access["vault"] / "objects" / info["unreferenced_ciphertext"][0]
        assert INTERRUPTED.encode() not in orphan.read_bytes()
        invoke(home, "import-text", **fields)
        verify_vault(home, access, 2, 1)
    return {"syscall": syscall, "published": after, "orphan_ciphertext": len(info["unreferenced_ciphertext"]),
            "previous_evidence_verified": True, "retry_verified": not after}


def rotation_case(root, library, edge):
    home, access, original = fixture(root)
    _, prior = invoke(home, "inspect", **access, id=original)
    syscall = crash_at(home, library, "vault.json", edge, "compartment-rotate-key", **access, confirmed=True)
    after = edge == "after"
    info = verify_vault(home, access, 1, 0 if after else 1)
    _, current = invoke(home, "inspect", **access, id=original)
    assert current["object"]["sha256"] == prior["object"]["sha256"]
    assert (current["object"] != prior["object"]) == after
    assert len(info["retired_ciphertext_present"]) == int(after)
    recovery = "compartment-retire-ciphertext" if after else "compartment-rotate-key"
    _, resumed = invoke(home, recovery, **access, confirmed=True)
    assert resumed["key_generation"] == 2 and not resumed["retirement_pending"]
    verified = verify_vault(home, access, 1, 0 if after else 1)
    assert verified["retired_ciphertext_present"] == []
    _, preserved = invoke(home, "evidence-verify", **access, id=original)
    assert preserved["verified"]
    return {"syscall": syscall, "new_generation_visible": after, "original_id_and_digest_preserved": True,
            "orphan_ciphertext": len(verified["unreferenced_ciphertext"]),
            "key_generation_after_recovery": 2, "retirement_complete": True}


def require_rejected(home, operation, **fields):
    try:
        invoke(home, operation, **fields)
    except subprocess.CalledProcessError as error:
        assert json.loads(error.stdout)["ok"] is False, operation
    else:
        raise AssertionError(f"{operation} unexpectedly succeeded")


def credential_case(root, library, edge, operation):
    home, access, original = fixture(root)
    vault = access["vault"]
    _, token = invoke(home, "recovery-enable", vault=vault, confirmed=True)
    recovery = {"vault": vault, "confirmed": True, "recovery_token": token["recovery_token"]}
    _, checkpoint = invoke(home, "ledger-checkpoint", vault=vault)
    trust = {"checkpoint": checkpoint, "trusted_public_key": checkpoint["public_key"]}
    _, before = invoke(home, "inspect", **access, id=original)
    _, initial = invoke(home, "vault-info", vault=vault)

    catalog = home / vault / "vault.json"
    ciphertext = catalog.parent / "objects" / before["object"].get("storage_id", original)
    previous_catalog = catalog.read_bytes()
    previous_ciphertext = ciphertext.read_bytes()
    replacement = "synthetic credential crash replacement passphrase"
    is_reset = operation == "recovery-reset"
    request = {**(recovery if is_reset else {"vault": vault}), "new_passphrase": replacement}
    syscall = crash_at(home, library, "vault.json", edge, operation, **request)
    published = edge == "after"
    assert (catalog.read_bytes() != previous_catalog) == published
    active = {"vault": vault, "passphrase": replacement if published else PASSWORD}
    rejected = PASSWORD if published else replacement
    require_rejected(home, "vault-info", vault=vault, passphrase=rejected)
    _, visible = invoke(home, "workstation-overview", **active)
    assert visible["vault"]["recovery_enabled"] == (not is_reset or not published)
    action = CREDENTIAL_OPERATIONS[operation]
    _, activity = invoke(home, "activity", **active)
    assert sum(entry["action"] == action for entry in activity["entries"]) == int(published)
    if not published:
        _, retried = invoke(home, operation, **request)
        assert retried["rewrapped"]

    current = {**access, "passphrase": replacement}
    require_rejected(home, "vault-info", vault=vault, passphrase=PASSWORD)
    _, overview = invoke(home, "workstation-overview", vault=vault, passphrase=replacement)
    final = overview["vault"]
    assert final["recovery_enabled"] == (not is_reset) and final["key_generation"] == initial["key_generation"]
    if is_reset:
        committed = catalog.read_bytes()
        require_rejected(home, "recovery-reset", **recovery, new_passphrase=PASSWORD)
        assert catalog.read_bytes() == committed
    else:
        copied = root / "recovery-copy"
        shutil.copytree(home, copied)
        _, reset = invoke(copied, "recovery-reset", **recovery, new_passphrase=PASSWORD)
        assert reset["rewrapped"] and not reset["recovery_enabled"]
        _, recovered_original = invoke(copied, "evidence-verify", **access, id=original)
        assert recovered_original["verified"]

    verified = verify_vault(home, {**current, **trust}, 1)
    assert verified["anchor"]["verified"] and verified["retired_ciphertext_present"] == []
    _, preserved = invoke(home, "inspect", **current, id=original)
    assert preserved["object"] == before["object"] and preserved["body"] == ORIGINAL
    assert ciphertext.read_bytes() == previous_ciphertext
    _, activity = invoke(home, "activity", **current)
    assert sum(entry["action"] == action for entry in activity["entries"]) == 1
    return {"syscall": syscall, "replacement_credential_visible_after_crash": published,
            "retry_committed": not published, "old_passphrase_retired": True,
            "recovery_token_remained_usable": not is_reset, "consumed_recovery_token_rejected": is_reset,
            "ledger_event_count": 1, "previous_checkpoint_verified": True,
            "key_generation_unchanged": True, "original_ciphertext_unchanged": True}


def vault_rotation_case(root, library, edge, *, during_retirement=False):
    home, access, original = fixture(root)
    vault = access["vault"]
    _, first = invoke(home, "inspect", **access, id=original)
    _, second = invoke(home, "compartment-create", vault=vault, name="Locked companion scope")
    companion = {"vault": vault, "compartment": second["id"]}
    _, second_record = invoke(home, "import-text", **companion, title="Companion original", source=INTERRUPTED)
    _, second_original = invoke(home, "inspect", **companion, id=second_record["id"])
    invoke(home, "compartment-lock", **companion)
    _, token = invoke(home, "recovery-enable", vault=vault, confirmed=True)
    recovery = {"vault": vault, "confirmed": True, "recovery_token": token["recovery_token"]}
    _, checkpoint = invoke(home, "ledger-checkpoint", vault=vault)
    trust = {"checkpoint": checkpoint, "trusted_public_key": checkpoint["public_key"]}
    _, identity = invoke(home, "courier-identity", vault=vault)
    backup = root / "backup-before-rotation"
    backup.mkdir(mode=0o700)
    invoke(home, "backup-create", vault=vault, destination=str(backup))

    catalog = home / vault / "vault.json"
    previous_catalog = catalog.read_bytes()
    replacement = "synthetic root rotation replacement passphrase"
    rotate = {"vault": vault, "confirmed": True, "confirmed_retire_recovery": True,
              "new_passphrase": replacement}
    old_objects = {
        access["compartment"]: first["object"].get("storage_id", first["id"]),
        companion["compartment"]: second_original["object"].get("storage_id", second_original["id"]),
    }
    # The retirement plan visits the compartments in sorted identifier order.
    target = old_objects[min(old_objects)] if during_retirement else "vault.json"
    syscall = crash_at(home, library, target, edge, "vault-rotate-key", **rotate)
    published = edge == "after"
    assert (catalog.read_bytes() != previous_catalog) == published
    _, visible = invoke(home, "vault-info", vault=vault, passphrase=replacement if published else PASSWORD)
    assert visible["key_generation"] == (2 if published else 1)
    require_rejected(home, "vault-info", vault=vault, passphrase=PASSWORD if published else replacement)
    current = {"vault": vault, "passphrase": replacement}
    expected_retired = set(old_objects.values())
    if published:
        initial = verify_vault(home, current, 2)
        remaining = expected_retired - {target} if during_retirement else expected_retired
        assert set(initial["retired_ciphertext_present"]) == remaining
        assert all((catalog.parent / "objects" / name).exists() == (name in remaining)
                   for name in expected_retired)
        require_rejected(home, "recovery-reset", **recovery, new_passphrase=PASSWORD)
        _, finished = invoke(home, "vault-retire-ciphertext", **current, confirmed=True)
    else:
        initial = verify_vault(home, {"vault": vault}, 2, 2)
        assert initial["retired_ciphertext_present"] == []
        # Use a disposable copy to prove the previously active recovery token without changing the live fixture.
        copied = root / "recovery-copy"
        shutil.copytree(home, copied)
        invoke(copied, "recovery-reset", **recovery, new_passphrase=replacement)
        verify_vault(copied, current, 2, 2)
        _, finished = invoke(home, "vault-rotate-key", **rotate)
    assert finished["key_generation"] == 2 and finished["retired"] == 2
    assert not finished["retirement_pending"] and not finished["recovery_enabled"]
    require_rejected(home, "vault-info", vault=vault)
    require_rejected(home, "recovery-reset", **recovery, new_passphrase=PASSWORD)
    _, retired = invoke(home, "vault-retire-ciphertext", **current, confirmed=True)
    assert retired["retired"] == 0 and retired["key_generation"] == 2 and not retired["retirement_pending"]
    _, restored = invoke(home, "verify", **current, **trust)
    assert restored["objects_verified"] == 2 and restored["anchor"]["verified"]
    assert restored["retired_ciphertext_present"] == []
    assert len(restored["unreferenced_ciphertext"]) == (0 if published else 2)
    assert not any((catalog.parent / "objects" / name).exists() for name in expected_retired)
    _, current_identity = invoke(home, "courier-identity", **current)
    assert current_identity == identity
    locked = {**companion, "passphrase": replacement}
    require_rejected(home, "inspect", **locked, id=second_record["id"])
    invoke(home, "compartment-unlock", **locked)
    for scope, previous in ((access, first), (companion, second_original)):
        _, preserved = invoke(home, "inspect", **scope, passphrase=replacement, id=previous["id"])
        assert preserved["body"] in (ORIGINAL, INTERRUPTED) and preserved["body"] == previous["body"]
        assert preserved["object"]["sha256"] == previous["object"]["sha256"]
    _, restored_backup = invoke(home, "backup-verify", vault=vault, source=str(backup), **trust)
    assert restored_backup["objects_verified"] == 2 and restored_backup["anchor"]["verified"]
    return {"syscall": syscall, "new_generation_visible": published,
            "old_objects_already_unlinked": int(during_retirement),
            "old_recovery_token_verified_on_copy_before_publication": not published,
            "old_passphrase_and_recovery_token_rejected_after_rotation": True,
            "old_backup_and_checkpoint_verified": True,
            "courier_identity_preserved": True, "locked_compartment_preserved": True,
            "originals_after_recovery": restored["objects_verified"],
            "orphan_ciphertext": len(restored["unreferenced_ciphertext"]),
            "key_generation_after_recovery": 2, "retirement_idempotent": True}


def snapshot_case(root, library, edge, kind):
    home, access, _ = fixture(root)
    backup = root / "backup"
    backup.mkdir(mode=0o700)
    operation = "backup-create"
    fields = {**access, "destination": str(backup)}
    target_home = home
    target = backup
    if kind == "restore":
        invoke(home, operation, **fields)
        target = root / "restore"
        target.mkdir(mode=0o700)
        target_home = target
        operation = "backup-restore"
        fields = {**access, "source": str(backup)}
    vault = access["vault"]
    syscall = crash_at(target_home, library, vault, edge, operation, **fields)
    after = edge == "after"
    assert (target / vault).is_dir() == after
    assert (target / (".citadel-" + kind + "-" + vault)).is_dir() != after
    if not after:
        invoke(target_home, operation, **fields, resume=True)
    else:
        try:
            invoke(target_home, operation, **fields)
        except subprocess.CalledProcessError as error:
            assert json.loads(error.stdout)["ok"] is False
        else:
            raise AssertionError("existing snapshot was replaced")
    _, backup_receipt = invoke(home, "backup-verify", **access, source=str(backup))
    assert backup_receipt["health"] == "verified" and backup_receipt["objects_verified"] == 1
    verify_vault(home, access, 1)
    if kind == "restore":
        verify_vault(target, access, 1)
    return {"syscall": syscall, "published_before_termination": after, "resumed": not after,
            "verified_backup_originals": 1, "existing_destination_rejected": after}


def replica_case(root, library, edge):
    home, access, original = fixture(root)
    vault = access["vault"]
    source, target = root / "backup", root / "replica"
    for directory in (source, target):
        directory.mkdir(mode=0o700)
    _, token = invoke(home, "recovery-enable", vault=vault, confirmed=True)
    _, backup = invoke(home, "backup-create", vault=vault, destination=str(source))
    kit_passphrase = "synthetic replica crash recovery kit"
    _, kit = invoke(home, "backup-recovery-kit", vault=vault, source=str(source),
                    recovery_token=token["recovery_token"], kit_passphrase=kit_passphrase, confirmed=True)
    credentials = {"vault": vault, "recovery_kit": kit["recovery_kit"], "kit_passphrase": kit_passphrase}
    request = {**credentials, "source": str(source), "destination": str(target), "confirmed": True}
    tracked = ["vault.json", "backup-manifest.json", "objects/" + original]
    source_bytes = {name: (source / vault / name).read_bytes() for name in tracked}
    live_catalog = (home / vault / "vault.json").read_bytes()

    syscall = crash_at(home, library, vault, edge, "backup-replicate", **request)
    published = edge == "after"
    stage, slot = target / (".citadel-backup-" + vault), target / vault
    assert slot.is_dir() == published and stage.is_dir() != published
    if not published:
        assert (stage / ".snapshot-plan.json").is_file()
        require_rejected(home, "backup-replicate", **request)
        _, resumed = invoke(home, "backup-replicate", **request, resume=True)
        assert resumed["snapshot_id"] == backup["snapshot_id"]
    require_rejected(home, "backup-replicate", **request, resume=True)
    assert slot.is_dir() and not stage.exists()
    for name, content in source_bytes.items():
        assert (slot / name).read_bytes() == (source / vault / name).read_bytes() == content
    assert (home / vault / "vault.json").read_bytes() == live_catalog
    restored = root / "restore-from-replica"
    restored.mkdir(mode=0o700)
    replacement = "synthetic replica restored passphrase"
    invoke(restored, "backup-restore", **credentials, source=str(target),
           new_passphrase=replacement, confirmed=True)
    _, evidence = invoke(restored, "inspect", **access, passphrase=replacement, id=original)
    assert evidence["body"] == ORIGINAL
    verify_vault(restored, {"vault": vault, "passphrase": replacement}, 1)
    return {"syscall": syscall, "published_before_termination": published, "resumed": not published,
            "exact_snapshot_and_source_preserved": True, "existing_destination_rejected": True,
            "restored_original_with_source_recovery_kit": True}


def export_case(root, library, edge):
    home, access, original = fixture(root)
    export = root / "export"
    export.mkdir(mode=0o700)
    destination = export / "synthetic-export.bin"
    _, ticket = invoke(home, "export-original-propose", **access, id=original, destination=str(destination))
    fields = {**access, "id": ticket["id"], "destination": str(destination), "sha256": ticket["sha256"]}
    syscall = crash_at(home, library, destination.name, edge, "export-original-approve", **fields)
    after = edge == "after"
    assert destination.is_file() == after
    if after:
        assert destination.read_bytes() == ORIGINAL.encode()
    residue = list(export.glob(".citadel-export-*"))
    assert len(residue) == int(not after)
    if residue:
        assert residue[0].read_bytes() == ORIGINAL.encode()
        assert stat.S_IMODE(residue[0].stat().st_mode) == 0o600
        assert residue[0].stat().st_nlink == 1
    if after:
        assert stat.S_IMODE(destination.stat().st_mode) == 0o600
        assert destination.stat().st_nlink == 1
    try:
        invoke(home, "export-original-approve", **fields)
    except subprocess.CalledProcessError as error:
        assert json.loads(error.stdout)["ok"] is False
    else:
        raise AssertionError("interrupted approval was reusable")
    verify_vault(home, access, 1)
    _, activity = invoke(home, "activity", **access)
    actions = [event["action"] for event in activity["entries"] if event["subject"] == ticket["id"]]
    assert actions == ["original.propose", "original.consume"]
    return {"syscall": syscall, "published": after, "single_use_ticket_consumed": True,
            "completion_receipt_missing": True, "private_plaintext_residue": bool(residue)}


def lockdown_case(root, library, edge):
    home, access, original = fixture(root)
    invoke(home, "offline-set", offline=True, confirmed=True)
    control = home / "protection.json"
    previous = control.read_bytes()
    _, ticket = invoke(home, "export-propose", **access, id=original, destination="local-stdout")

    def rejected(operation, **fields):
        try:
            invoke(home, operation, **fields)
        except subprocess.CalledProcessError as error:
            assert json.loads(error.stdout)["ok"] is False
        else:
            raise AssertionError(f"{operation} unexpectedly succeeded")

    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    env = {**os.environ, "CITADEL_HOME": str(home)}
    with subprocess.Popen([REPO / "citadel", "--json", "start", str(port)], env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as api:
        try:
            assert select.select([api.stdout], [], [], 15)[0], "listener did not announce startup"
            readiness = json.loads(api.stdout.readline())["result"]
            assert readiness["url"] == f"http://127.0.0.1:{port}/"
            token = readiness["access_code"]

            def authenticated_status():
                client = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                try:
                    client.request("GET", "/api/v1/capabilities", headers={"Authorization": "Bearer " + token})
                    return client.getresponse().status
                finally:
                    client.close()

            deadline = time.monotonic() + 5
            while True:
                try:
                    assert authenticated_status() == 200
                    break
                except ConnectionRefusedError:
                    assert time.monotonic() < deadline, "listener did not bind"
                    time.sleep(0.05)

            syscall = crash_at(home, library, control.name, edge, "lockdown", all=True, confirmed=True)
            after = edge == "after"
            current = control.read_bytes()
            assert (current != previous) == after
            _, status = invoke(home, "protection-status")
            assert status == {"offline": True, "all_vaults_default_locked": after}
            assert authenticated_status() == (403 if after else 200)
            if after:
                for field in ("session_epoch", "provider_epoch"):
                    assert json.loads(current)[field] != json.loads(previous)[field]
                rejected("vault-info", **access)
            else:
                verify_vault(home, access, 1)
                invoke(home, "lockdown", all=True, confirmed=True)
                assert authenticated_status() == 403

            _, unlocked = invoke(home, "vault-unlock", **access, confirmed=True)
            assert unlocked["locked"] is False
            rejected("export-approve", **access, id=ticket["id"], sha256=ticket["sha256"], destination="local-stdout")
            verify_vault(home, access, 1)
            assert authenticated_status() == 403
        finally:
            if api.poll() is None:
                api.terminate()
            api.communicate(timeout=8)
    return {"syscall": syscall, "lockdown_published": after, "firewall_stays_offline": True,
            "prior_listener_status_immediately_after_crash": 403 if after else 200,
            "approval_rejected_after_unlock": True, "original_verified_after_unlock": True}


def restore_catalog_case(root, library):
    home, access, original = fixture(root)
    backup = root / "backup"
    backup.mkdir(mode=0o700)
    restored = root / "restored"
    restored.mkdir(mode=0o700)
    vault = access["vault"]
    invoke(home, "backup-create", **access, destination=str(backup))
    request = {"operation": "backup-restore", "passphrase": PASSWORD, **access, "source": str(backup)}
    with fixture_process(restored, library, "vault.json", "after", resume_after_stop=True) as child:
        try:
            child.stdin.write((json.dumps(request) + "\n").encode())
            child.stdin.close()
            child.stdin = None
            assert select.select([child.stderr], [], [], 35)[0], "staged catalog was not observed"
            marker = child.stderr.readline().decode().strip().removeprefix(BOUNDARY_MARKER)
            assert marker in ("rename after", "renameat after"), marker
            deadline = time.monotonic() + 5
            while True:
                processes = subprocess.check_output(["ps", "-axo", "pgid=,state="], text=True, timeout=5)
                if any(group == str(child.pid) and state.startswith("T")
                       for group, state in (line.split() for line in processes.splitlines() if line.strip())):
                    break
                assert time.monotonic() < deadline, "staged restore process did not stop"
                time.sleep(0.02)
            staged_catalog = restored / f".citadel-restore-{vault}" / "vault.json"
            assert staged_catalog.is_file() and not (restored / vault).exists()
            staged_catalog.write_text("synthetic staged catalog corruption", encoding="utf-8")
            os.killpg(child.pid, signal.SIGCONT)
            output, _ = child.communicate(timeout=15)
            assert child.returncode == 1 and json.loads(output)["ok"] is False
        finally:
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait(timeout=8)
    assert not (restored / vault).exists() and staged_catalog.is_file()
    invoke(restored, "backup-restore", **access, source=str(backup), resume=True)
    _, verified = invoke(restored, "evidence-verify", **access, id=original)
    assert verified["verified"]
    return {"operation": RESTORE_CATALOG_CHECK, "syscall": marker.split()[0], "damaged_catalog_rejected": True,
            "failed_restore_remained_unpublished": True, "original_verified_after_resume": True}


def main():
    if not __debug__:
        raise SystemExit("Run the crash matrix with Python assertions enabled.")
    if platform.system() != "Darwin":
        raise SystemExit("The process-crash matrix requires the macOS publication adapter.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--operation", choices=OPERATIONS + (RESTORE_CATALOG_CHECK, VAULT_RETIREMENT_CHECK), action="append",
                        help="Verify only the named operation.")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="citadel-crash-") as workspace:
        work = Path(workspace).resolve()
        library = work / "crash-boundaries.dylib"
        subprocess.run(["cc", "-std=c11", "-D_DARWIN_C_SOURCE", "-dynamiclib", "-Wall", "-Wextra", "-Werror",
                        REPO / "tests/crash_boundaries.c", "-o", library], check=True, timeout=30)
        checks = []
        for operation in OPERATIONS:
            if args.operation and operation not in args.operation:
                continue
            for edge in ("before", "after"):
                root = work / (operation + "-" + edge)
                root.mkdir(mode=0o700)
                if operation == "import":
                    result = import_case(root, library, edge)
                elif operation == "rotation":
                    result = rotation_case(root, library, edge)
                elif operation == "vault-rotation":
                    result = vault_rotation_case(root, library, edge)
                elif operation in CREDENTIAL_OPERATIONS:
                    result = credential_case(root, library, edge, operation)
                elif operation == "replica":
                    result = replica_case(root, library, edge)
                elif operation == "export":
                    result = export_case(root, library, edge)
                elif operation == "lockdown":
                    result = lockdown_case(root, library, edge)
                else:
                    result = snapshot_case(root, library, edge, operation)
                checks.append({"operation": operation, "edge": edge, **result})
        if not args.operation or VAULT_RETIREMENT_CHECK in args.operation:
            root = work / VAULT_RETIREMENT_CHECK
            root.mkdir(mode=0o700)
            checks.append({"operation": VAULT_RETIREMENT_CHECK, "edge": "after",
                           **vault_rotation_case(root, library, "after", during_retirement=True)})
        if not args.operation or RESTORE_CATALOG_CHECK in args.operation:
            root = work / RESTORE_CATALOG_CHECK
            root.mkdir(mode=0o700)
            checks.append(restore_catalog_case(root, library))
        print(json.dumps({"platform": platform.platform(), "termination": "SIGKILL process group for crash cases",
                          "cases_passed": len(checks),
                          "cases": checks}, indent=2))


if __name__ == "__main__":
    main()
