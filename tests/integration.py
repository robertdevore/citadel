"""End-to-end tests against the ordinary Citadel CLI and installed Kujo VM."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
PASSWORD = "fictional Meridian vault password"
NEW_PASSWORD = "fictional Meridian replacement password"
COURIER_PASSWORD = "fictional Courier transport passphrase"
MARKER = "Meridian calibration was 42 units."
MODEL = "qwen2.5-coder:1.5b-instruct"


class CitadelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="citadel-test-")
        self.addCleanup(self.tmp.cleanup)
        self.location = Path(self.tmp.name)
        self.home = self.location / "vaults"
        self.vault = self.call("vault-create", name="Meridian synthetic vault")["vault"]
        self.scope = self.call("compartment-create", name="Lab", classification=1)["id"]
        self.other = self.call("compartment-create", name="Private lab", classification=3)["id"]

    def call(self, operation, *, success=True, home=None, entry="request", **fields):
        payload = {"operation": operation, "passphrase": PASSWORD, **fields}
        if hasattr(self, "vault"):
            payload.setdefault("vault", self.vault)
        if hasattr(self, "scope"):
            payload.setdefault("compartment", self.scope)
        process = subprocess.run(
            [REPO / "citadel", entry], input=json.dumps(payload, ensure_ascii=False) + "\n",
            capture_output=True, text=True, timeout=140,
            env={**os.environ, "CITADEL_HOME": str(home or self.home)},
        )
        try:
            envelope = json.loads(process.stdout)
        except json.JSONDecodeError as error:
            self.fail(f"{operation} emitted no JSON: {process.stderr}: {error.msg}")
        self.assertEqual(success, envelope["ok"], (operation, envelope, process.stderr))
        self.assertEqual(success, process.returncode == 0, operation)
        self.assertEqual(process.stderr, "", operation)
        return envelope.get("result")

    def document(self, **changes):
        return self.call("import-text", **{"title": "Calibration report", "source": MARKER, **changes})

    def test_storage_isolation_and_classification(self):
        original = self.document()
        duplicate = self.document(title="Copy")
        confidential = self.document(compartment=self.other, title="Confidential synthetic report")
        self.assertEqual(duplicate["details"]["same_digest"], [original["id"]])
        self.assertEqual(confidential["classification"], 3)
        self.assertEqual(self.call("vault-list")["vaults"], [self.vault])
        self.assertEqual(self.call("records")["total"], 2)
        self.assertEqual(len(self.call("search", query="calibration")["hits"]), 2)
        self.call("inspect", id=original["id"], compartment=self.other, success=False)
        self.call("record-add", kind="finding", title="Cross-boundary", refs=[original["id"]],
                  compartment=self.other, success=False)
        derived = self.call("record-add", kind="finding", title="Restricted result",
                            classification=0, refs=[confidential["id"]], compartment=self.other)
        self.assertEqual(derived["classification"], 3)
        self.call("export-propose", destination="local-stdout", id=derived["id"],
                  compartment=self.other, success=False)
        self.call("compartment-lock")
        self.call("search", query="calibration", success=False)
        self.call("compartment-unlock")
        self.assertTrue(self.call("evidence-verify", id=original["id"])["verified"])
        self.assertEqual(self.call("verify")["objects_verified"], 3)
        for file in self.home.rglob("*"):
            if file.is_file():
                contents = file.read_bytes()
                for forbidden in (MARKER, PASSWORD, "Calibration report", "Confidential synthetic report"):
                    self.assertNotIn(forbidden.encode(), contents)
                self.assertEqual(file.stat().st_mode & 0o077, 0)

    def test_binary_and_authentication_failures(self):
        data = bytes(range(256)) * 4600
        source = self.location / "image.bin"
        source.write_bytes(data)
        symlink = self.location / "link.bin"
        symlink.symlink_to(source)
        self.call("import-file", title="Symbolic link", source=str(symlink), success=False)
        record = self.call("import-file", title="Binary fixture", source=str(source))
        self.assertEqual(record["details"]["extraction"], "stored")
        self.assertEqual(record["object"]["sha256"], hashlib.sha256(data).hexdigest())
        zero = self.location / "empty"
        zero.touch()
        self.assertEqual(self.call("import-file", title="Empty fixture", source=str(zero))["object"]["bytes"], 0)
        self.call("vault-info", passphrase="wrong password fixture", success=False)
        first = self.home / self.vault / "objects" / record["id"]
        original = first.read_bytes()
        altered = bytearray(original)
        altered[-1] ^= 1
        first.write_bytes(altered)
        self.call("verify", success=False)
        first.write_bytes(original[:-20])
        self.call("verify", success=False)
        first.write_bytes(original + b"tail")
        self.call("verify", success=False)
        first.write_bytes(original)
        other = self.document(compartment=self.other)
        second = first.with_name(other["id"])
        first.write_bytes(second.read_bytes())
        self.call("evidence-verify", id=record["id"], success=False)
        first.write_bytes(original)
        first.unlink()
        self.call("verify", success=False)

    def test_backup_restore_rewrap_and_no_replace(self):
        self.document()
        target = self.location / "backup"
        target.mkdir(mode=0o700)
        self.assertEqual(self.call("backup-create", destination=str(target))["vault"], self.vault)
        self.call("backup-create", destination=str(target), success=False)
        self.assertEqual(self.call("backup-verify", source=str(target))["objects_verified"], 1)
        recovered = self.location / "recovery"
        self.call("backup-restore", source=str(target), home=recovered)
        self.assertEqual(self.call("search", query="42 units", home=recovered)["hits"][0]["excerpt"], MARKER)
        self.call("backup-restore", source=str(target), home=recovered, success=False)
        self.call("rewrap", new_passphrase=NEW_PASSWORD)
        self.call("verify", success=False)
        self.assertEqual(self.call("verify", passphrase=NEW_PASSWORD)["objects_verified"], 1)
        self.assertEqual(self.call("backup-verify", source=str(target))["objects_verified"], 1)

    def test_authorization_and_courier(self):
        record = self.document()
        dest = "local-stdout"
        ticket = self.call("export-propose", destination=dest, id=record["id"])
        self.assertEqual(ticket["preview"], MARKER)
        fields = {"destination": dest, "id": ticket["id"], "sha256": ticket["sha256"]}
        self.call("export-approve", **{**fields, "sha256": "0" * 64}, success=False)
        self.call("export-approve", **{**fields, "destination": "https://example.invalid"}, success=False)
        self.call("export-approve", **fields, compartment=self.other, success=False)
        self.assertEqual(self.call("export-approve", **fields)["payload"], MARKER)
        self.call("export-approve", **fields, success=False)
        ticket = self.call("courier-propose", destination=dest, id=record["id"])
        fields = {"destination": dest, "id": ticket["id"], "sha256": ticket["sha256"]}
        self.call("export-approve", **fields, success=False)
        package = self.call("courier-create", **fields, package_passphrase=COURIER_PASSWORD)["package"]
        self.assertNotIn(MARKER, json.dumps(package))
        self.call("courier-import", package=package, package_passphrase=PASSWORD, success=False)
        imported = self.call("courier-import", package=package, package_passphrase=COURIER_PASSWORD,
                             compartment=self.other)
        self.assertEqual(imported["classification"], 3)
        self.assertEqual(imported["details"]["origin"], record["id"])
        ticket = self.call("export-propose", destination=dest, id=record["id"])
        self.call("compartment-lock")
        self.call("compartment-unlock")
        self.call("export-approve", destination=dest, id=ticket["id"], sha256=ticket["sha256"], success=False)

    def test_verified_original_export_requires_explicit_private_destination(self):
        source = self.location / "input.bin"
        expected = bytes(range(256)) * 200
        source.write_bytes(expected)
        original = self.call("import-file", title="Binary synthetic export", source=str(source))
        self.call("export-original-propose", id=original["id"],
                  destination=str(self.home / "plaintext.bin"), success=False)
        out = self.location / "output.bin"
        ticket = self.call("export-original-propose", id=original["id"], destination=str(out))
        fields = {"id": ticket["id"], "sha256": ticket["sha256"], "destination": str(out)}
        self.call("export-original-approve", **{**fields, "destination": str(out) + ".altered"}, success=False)
        self.assertFalse(out.exists())
        receipt = self.call("export-original-approve", **fields)
        self.assertEqual(receipt["sha256"], hashlib.sha256(expected).hexdigest())
        self.assertEqual(out.read_bytes(), expected)
        self.assertEqual(out.stat().st_mode & 0o077, 0)
        self.call("export-original-approve", **fields, success=False)
        damaged_out = self.location / "damaged.bin"
        ticket = self.call("export-original-propose", id=original["id"], destination=str(damaged_out))
        ciphertext = self.home / self.vault / "objects" / original["id"]
        contents = ciphertext.read_bytes()
        ciphertext.write_bytes(contents[:-1])
        self.call("export-original-approve", id=ticket["id"], sha256=ticket["sha256"],
                  destination=str(damaged_out), success=False)
        self.assertFalse(damaged_out.exists())
        self.assertEqual(list(self.location.glob(".citadel-export-*")), [])

    def test_recipient_courier_requires_pinned_sender_and_recipient(self):
        original = self.document()
        recipient = self.call("vault-create", name="Recipient synthetic vault")["vault"]
        recipient_scope = self.call("compartment-create", vault=recipient, name="Inbox")["id"]
        sender_key = self.call("courier-identity")["signing_key"]
        destination = self.call("courier-identity", vault=recipient)["destination"]
        ticket = self.call("courier-recipient-propose", id=original["id"], destination=destination)
        package = self.call("courier-recipient-create", id=ticket["id"], destination=destination,
                            sha256=ticket["sha256"])["package"]
        self.assertNotIn(MARKER, json.dumps(package))
        to_recipient = {"vault": recipient, "compartment": recipient_scope, "trusted_sender": sender_key}
        self.call("courier-recipient-import", package=package, trusted_sender=sender_key, success=False)
        self.call("courier-recipient-import", package=package, **{**to_recipient, "trusted_sender": "0" * 64},
                  success=False)
        bad = {**package, "ciphertext": "A" * len(package["ciphertext"])}
        self.call("courier-recipient-import", package=bad, **to_recipient, success=False)
        imported = self.call("courier-recipient-import", package=package, **to_recipient)
        self.assertEqual(imported["details"]["sender_signing_key"], sender_key)
        self.assertEqual(imported["details"]["origin"], original["id"])

    def test_trusted_checkpoint_detects_complete_rollback(self):
        self.document()
        vault_file = self.home / self.vault / "vault.json"
        old = vault_file.read_bytes()
        second = self.document(title="Later document")
        anchor = self.call("ledger-checkpoint")
        fields = {"checkpoint": anchor, "trusted_public_key": anchor["public_key"]}
        self.assertTrue(self.call("verify", **fields)["anchor"]["verified"])
        vault_file.write_bytes(old)
        (vault_file.parent / "objects" / second["id"]).unlink()
        self.assertEqual(self.call("verify")["objects_verified"], 1)
        self.call("verify", **fields, success=False)

    def test_intelligence_graph_timeline_mission(self):
        original = self.document()
        lab = self.call("record-add", kind="entity", title="Meridian Lab", refs=[original["id"]])
        project = self.call("record-add", kind="entity", title="Calibration project")
        edge = self.call("record-add", kind="relationship", title="Lab manages project",
                         refs=[lab["id"], project["id"]],
                         details={"from": lab["id"], "to": project["id"], "relation": "manages"})
        self.assertEqual(self.call("graph")["edges"][0]["id"], edge["id"])
        self.call("record-add", kind="event", title="Calibrated", refs=[original["id"]],
                  details={"date": "2026-11-03"})
        self.call("record-add", kind="event", title="Planned", details={"date": "2026-11-02"})
        self.assertEqual([item["title"] for item in self.call("timeline")["events"]], ["Planned", "Calibrated"])
        self.call("record-add", kind="event", title="Bad date", details={"date": "2026-02-30"}, success=False)
        mission = self.call("record-add", kind="mission", title="Calibration verification",
                            body="Track the synthetic result.", refs=[original["id"]])
        dossier = self.call("mission-brief", id=mission["id"], title="Technical briefing")
        body = self.call("inspect", id=dossier["id"])["body"]
        self.assertIn(MARKER, body)
        self.assertIn(original["id"], body)
        self.assertEqual(self.call("analyst-sources", query="evidence unavailable")["status"],
                         "insufficient-evidence")

    def test_concurrency_archive_and_orphan_receipt(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as jobs:
            first = jobs.submit(self.document, title="Writer one")
            second = jobs.submit(self.document, title="Writer two")
            first.result()
            second.result()
        self.assertEqual(self.call("records")["total"], 2)
        orphan = self.home / self.vault / "objects" / ".stage-fixture"
        orphan.touch()
        self.assertEqual(self.call("verify")["unreferenced_ciphertext"], [orphan.name])
        self.call("vault-archive")
        self.call("records", success=False)
        self.call("vault-unarchive")
        self.assertEqual(self.call("records")["total"], 2)

    def test_recovery_credential_is_explicit_and_retired(self):
        self.document()
        self.call("recovery-enable", success=False)
        recovery = self.call("recovery-enable", confirmed=True)["recovery_token"]
        self.assertEqual(len(recovery), 43)
        self.assertNotIn(recovery.encode(), (self.home / self.vault / "vault.json").read_bytes())
        self.call("rewrap", new_passphrase=NEW_PASSWORD)
        self.call("recovery-reset", recovery_token=recovery, new_passphrase=PASSWORD, confirmed=True)
        self.call("recovery-reset", recovery_token=recovery, new_passphrase=NEW_PASSWORD, confirmed=True, success=False)
        self.assertEqual(self.call("verify")["objects_verified"], 1)

    def test_contradictions_duplicates_and_immutable_revision_history(self):
        first = self.document()
        copy = self.document(title="Repeated source")
        other = self.document(title="Independent claim", source="Meridian result was 51 units.")
        claim = self.call("record-add", kind="claim", title="Instrument result",
                          details={"support": [first["id"], copy["id"]], "contradiction": [other["id"]]})
        assessment = self.call("claim-assess", id=claim["id"])
        self.assertEqual(assessment["status"], "conflicting-evidence")
        self.assertEqual(len(assessment["support_groups"]), 1)
        self.assertEqual(assessment["independence"], "unverified")
        revision = self.call("record-revise", id=claim["id"], title="Revised claim", classification=0)
        self.assertEqual(revision["classification"], 1)
        self.assertEqual(self.call("inspect", id=revision["id"])["previous_revision"], claim["id"])
        self.assertEqual(self.call("inspect", id=claim["id"])["title"], "Instrument result")
        self.call("record-revise", id=first["id"], title="Attempt to replace original", success=False)

    def test_signed_activity_checkpoint(self):
        self.document()
        data = self.call("ledger-checkpoint")
        self.assertEqual(self.call("ledger-checkpoint-verify", checkpoint=data,
                                   trusted_public_key=data["public_key"])["head"], data["head"])
        self.call("ledger-checkpoint-verify", checkpoint={**data, "entries": data["entries"] + 1},
                  trusted_public_key=data["public_key"], success=False)
        self.call("ledger-checkpoint-verify", checkpoint=data, trusted_public_key="0" * 64, success=False)

    def test_overwatch_contract(self):
        payload = json.dumps({"source": "synthetic", "measurements": [
            {"module": "network", "metric": "latency", "unit": "ms",
             "samples": 2, "low": 40, "mean": 42, "high": 44}]})
        digest = hashlib.sha256(payload.encode()).hexdigest()
        envelope = json.dumps({"schema": "overwatch.environment-summary/v1", "producer": "overwatch/0.1.0",
                               "digest_algorithm": "sha256", "digest": digest, "payload_json": payload})
        fields = {"title": "Synthetic Overwatch", "source": envelope,
                  "expected_digest": digest, "classification": 0}
        self.call("overwatch-import", **fields, success=False)
        self.call("overwatch-import", **{**fields, "expected_digest": "0" * 64}, authorized=True, success=False)
        result = self.call("overwatch-import", **fields, authorized=True)
        self.assertEqual(result["classification"], 2)
        self.assertEqual(result["details"]["exchange_digest"], digest)
        self.assertTrue(self.call("overwatch-import", **fields, authorized=True)["duplicate"])

    def test_compartment_rotation_preserves_evidence_and_invalidates_old_tickets(self):
        original = self.document()
        opaque_source = self.location / "multiframe.bin"
        opaque_source.write_bytes(bytes(range(256)) * 700)
        binary = self.call("import-file", title="Binary evidence", source=str(opaque_source))
        empty_source = self.location / "empty.bin"
        empty_source.touch()
        empty = self.call("import-file", title="Empty evidence", source=str(empty_source))
        outside = self.document(compartment=self.other)
        objects = self.home / self.vault / "objects"
        old = {item["id"]: (objects / item["id"]).read_bytes() for item in (original, binary, empty, outside)}
        ticket = self.call("export-propose", id=original["id"], destination="local-stdout")
        self.call("compartment-rotate-key", success=False)
        self.call("compartment-rotate-key", confirmed=True, compartment="A" * 24, success=False)
        result = self.call("compartment-rotate-key", confirmed=True)
        self.assertEqual(result["key_generation"], 2)
        self.assertEqual(result["retired"], 3)
        self.assertFalse(result["retirement_pending"])
        self.assertEqual((objects / outside["id"]).read_bytes(), old[outside["id"]])
        for item in (original, binary, empty):
            current = self.call("inspect", id=item["id"])["object"]
            self.assertEqual(current["sha256"], item["object"]["sha256"])
            self.assertEqual(current["id"], item["id"])
            self.assertFalse((objects / item["id"]).exists())
            new_path = objects / current["storage_id"]
            encrypted = new_path.read_bytes()
            self.assertNotEqual(encrypted, old[item["id"]])
            self.call("evidence-verify", id=item["id"])
            new_path.write_bytes(old[item["id"]])
            self.call("evidence-verify", id=item["id"], success=False)
            new_path.write_bytes(encrypted)
        self.call("export-approve", id=ticket["id"], destination=ticket["destination"],
                  sha256=ticket["sha256"], success=False)
        destination = self.location / "rotated-export.bin"
        approved = self.call("export-original-propose", id=binary["id"], destination=str(destination))
        self.call("export-original-approve", id=approved["id"], sha256=approved["sha256"],
                  destination=str(destination))
        self.assertEqual(destination.read_bytes(), opaque_source.read_bytes())
        target = self.location / "backup"
        target.mkdir(mode=0o700)
        self.call("backup-create", destination=str(target))
        self.assertEqual(self.call("backup-verify", source=str(target))["objects_verified"], 4)
        restored = self.location / "restored"
        self.call("backup-restore", source=str(target), home=restored)
        self.call("evidence-verify", id=binary["id"], home=restored)
        self.assertEqual(self.call("search", query="calibration")["hits"][0]["id"], original["id"])
        result = self.call("compartment-rotate-key", confirmed=True)
        self.assertEqual(result["key_generation"], 3)
        self.assertEqual(self.call("verify")["unreferenced_ciphertext"], [])

    def test_vault_rotation_changes_all_storage_keys_and_preserves_identity(self):
        records = [self.document(), self.document(compartment=self.other)]
        objects = self.home / self.vault / "objects"
        originals = {item["id"]: (objects / item["id"]).read_bytes() for item in records}
        checkpoint = self.call("ledger-checkpoint")
        identity = self.call("courier-identity")
        token = self.call("recovery-enable", confirmed=True)["recovery_token"]
        target = self.location / "old-backup"
        target.mkdir(mode=0o700)
        self.call("backup-create", destination=str(target))
        self.call("compartment-lock", compartment=self.other)
        before = (objects.parent / "vault.json").read_bytes()
        self.call("vault-rotate-key", confirmed=True, new_passphrase=NEW_PASSWORD, success=False)
        self.call("vault-rotate-key", confirmed=True, confirmed_retire_recovery=True,
                  new_passphrase=PASSWORD, success=False)
        self.assertEqual((objects.parent / "vault.json").read_bytes(), before)
        rotation = self.call("vault-rotate-key", confirmed=True, confirmed_retire_recovery=True,
                             new_passphrase=NEW_PASSWORD)
        self.assertEqual(rotation["key_generation"], 2)
        self.assertEqual(rotation["retired"], 2)
        self.assertFalse(rotation["recovery_enabled"])
        self.assertFalse(rotation["retirement_pending"])
        self.call("vault-info", success=False)
        self.call("recovery-reset", confirmed=True, recovery_token=token, new_passphrase=PASSWORD,
                  success=False)
        auth = {"passphrase": NEW_PASSWORD}
        verified = self.call("verify", checkpoint=checkpoint, trusted_public_key=checkpoint["public_key"],
                             **auth)
        self.assertTrue(verified["anchor"]["verified"])
        self.assertEqual(verified["objects_verified"], 2)
        self.assertEqual(self.call("courier-identity", **auth), identity)
        self.call("inspect", id=records[1]["id"], compartment=self.other, success=False, **auth)
        self.call("compartment-unlock", compartment=self.other, **auth)
        for record, scope in zip(records, [self.scope, self.other]):
            original = originals[record["id"]]
            new_id = self.call("inspect", id=record["id"], compartment=scope, **auth)["object"]["storage_id"]
            self.assertFalse((objects / record["id"]).exists())
            self.assertNotEqual((objects / new_id).read_bytes(), original)
        self.assertEqual(self.call("backup-verify", source=str(target))["objects_verified"], 2)

    def test_rotation_keeps_catalog_authoritative_when_staging_fails(self):
        first, damaged = sorted((self.document(), self.document(title="Damaged fixture")),
                                key=lambda item: item["id"])
        vault = self.home / self.vault
        source = vault / "objects" / damaged["id"]
        ciphertext = source.read_bytes()
        source.write_bytes(ciphertext[:-5])
        before = (vault / "vault.json").read_bytes()
        self.call("compartment-rotate-key", confirmed=True, success=False)
        self.call("vault-rotate-key", confirmed=True, new_passphrase=NEW_PASSWORD, success=False)
        self.assertEqual((vault / "vault.json").read_bytes(), before)
        self.call("vault-info", passphrase=NEW_PASSWORD, success=False)
        self.call("evidence-verify", id=first["id"])
        source.write_bytes(ciphertext)
        result = self.call("verify")
        self.assertEqual(result["objects_verified"], 2)
        self.assertEqual(len(result["unreferenced_ciphertext"]), 2)
        self.assertEqual(self.call("compartment-rotate-key", confirmed=True)["key_generation"], 2)

    @unittest.skipUnless(os.uname().sysname == "Darwin", "requires macOS immutable file flags")
    def test_ciphertext_retirement_resumes_after_unlink_failure(self):
        original = self.document()
        ciphertext = self.home / self.vault / "objects" / original["id"]
        subprocess.run(["chflags", "uchg", ciphertext], check=True)
        try:
            rotation = self.call("compartment-rotate-key", confirmed=True)
            self.assertEqual(rotation["key_generation"], 2)
            self.assertTrue(rotation["retirement_pending"])
            self.assertEqual(self.call("verify")["retired_ciphertext_present"], [original["id"]])
            self.call("compartment-rotate-key", confirmed=True, success=False)
        finally:
            subprocess.run(["chflags", "nouchg", ciphertext], check=True)
        resumed = self.call("compartment-retire-ciphertext", confirmed=True)
        self.assertFalse(resumed["retirement_pending"])
        self.assertEqual(resumed["retired"], 1)
        self.assertFalse(ciphertext.exists())
        self.assertEqual(self.call("verify")["retired_ciphertext_present"], [])
        self.assertEqual(self.call("compartment-retire-ciphertext", confirmed=True)["retired"], 0)

    def test_model_approval_and_source_guards(self):
        scope = self.call("compartment-create", name="Public sources", classification=0)["id"]
        public = self.document(compartment=scope, classification=0)
        self.document(compartment=scope, classification=1, source="Meridian private copy.")
        proposer = {"query": "Which source includes the Meridian calibration result?",
                    "retrieval_query": "Meridian", "model": MODEL, "compartment": scope}
        self.call("analyst-propose", **proposer, success=False)
        self.call("compartment-policy", compartment=scope, model_enabled=True)
        ticket = self.call("analyst-propose", **proposer)
        self.assertEqual([hit["id"] for hit in ticket["sources"]], [public["id"]])
        self.assertNotIn("private copy", ticket["payload"])
        approver = {**proposer, "id": ticket["id"], "sha256": ticket["sha256"],
                    "destination": ticket["destination"], "public_query_confirmed": True}
        self.call("analyst-approve", **approver, success=False)
        self.call("analyst-approve", **{**approver, "query": "Modified question"},
                  entry="analyst-request", success=False)

    @unittest.skipUnless(os.environ.get("CITADEL_OLLAMA_TEST") == "1", "requires local-only Ollama")
    def test_model_live_extracts_verified_references_only(self):
        scope = self.call("compartment-create", name="Synthetic public sources", classification=0)["id"]
        public = self.document(compartment=scope, classification=0)
        proposer = {"query": "Which source includes the Meridian calibration result?",
                    "retrieval_query": "Meridian", "model": MODEL, "compartment": scope}
        self.call("analyst-propose", **proposer, success=False)
        self.call("compartment-policy", compartment=scope, model_enabled=True)
        ticket = self.call("analyst-propose", **proposer)
        approver = {**proposer, "id": ticket["id"], "sha256": ticket["sha256"],
                    "destination": ticket["destination"], "public_query_confirmed": True}
        selected = self.call("analyst-approve", **approver, entry="analyst-request")
        if selected["status"] == "sources-selected":
            self.assertEqual([hit["id"] for hit in selected["sources"]], [public["id"]])
            self.assertEqual(selected["sources"][0]["excerpt"], MARKER)
        else:
            self.assertEqual(selected["status"], "insufficient-evidence")
            self.assertEqual(selected["sources"], [])
        self.call("analyst-approve", **approver, entry="analyst-request", success=False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
