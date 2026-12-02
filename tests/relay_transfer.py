"""Verify reviewed record exchange, retries and immutable conflicts on local Relay peers."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import unittest
from functools import partial

import integration

LAUNCHER = Path(os.environ.get("CITADEL_TRANSFER_TEST_LAUNCHER", integration.REPO / "citadel")).resolve()


class RelayTransferTests(unittest.TestCase):
    setUp = integration.CitadelTests.setUp

    def call(self, *args, **kwargs):
        return integration.CitadelTests.call(self, *args, executable=LAUNCHER, **kwargs)

    def named_relay(self, action, **fields):
        request = {"vault": self.vault, "passphrase": integration.PASSWORD, **fields}
        result = subprocess.run([LAUNCHER, "--json", "relay", action, "--stdin"],
                                input=json.dumps(request), capture_output=True, text=True, timeout=15,
                                env={**os.environ, "CITADEL_HOME": str(self.home)})
        response = json.loads(result.stdout)
        self.assertEqual(result.returncode, 0, response)
        self.assertTrue(response["ok"], response)
        return response["result"]

    def test_encrypted_batches_and_acknowledgements(self):
        authority = self.call
        scope = authority("compartment-create", name="Synthetic Relay source", classification=0)["id"]
        source = authority("relay-initialize", role="authority", confirmed=True)["device"]
        alternate = self.location / "peer"
        peer = partial(self.call, home=alternate)
        vault = peer("vault-create", name="Synthetic Relay destination")["vault"]
        peer = partial(peer, vault=vault)
        target = peer("compartment-create", name="Separate local target", classification=0)["id"]
        local_other = peer("compartment-create", name="Outside destination", classification=0)["id"]
        device = peer("relay-initialize", role="device", confirmed=True)["device"]
        sender, recipient = source["fingerprint"], device["fingerprint"]
        members = {sender: {"card": source, "grants": {scope: "write"}},
                   recipient: {"card": device, "grants": {scope: "read"}}}
        group = authority("relay-publish", expected_previous="genesis", members=members, confirmed=True)
        trusted = {"trusted_authority": group["membership"]["authority_key"],
                   "trusted_membership_sha256": group["membership_sha256"], "confirmed": True}
        signaled = authority("relay-envelope", recipient=recipient, confirmed=True)
        peer("relay-accept", envelope=signaled, **trusted)
        authority("offline-set", offline=True, confirmed=True)
        peer("offline-set", offline=True, confirmed=True)
        authority("relay-bind", remote_scope=scope, compartment=scope, confirmed=True)
        peer("relay-bind", remote_scope=scope, compartment=target, confirmed=True)
        peer("relay-bind", remote_scope=scope, compartment=local_other, confirmed=True, success=False)

        original_text = "The fictional Relay gauge recorded 62 units at sunrise."
        doc = authority("import-text", compartment=scope, source=original_text, classification=0, title="Gauge original")
        note = authority("record-add", compartment=scope, kind="note", title="Shift annotation", body="Review the gauge.",
                         classification=0, refs=[doc["id"]])
        selection = [{"id": doc["id"], "include_original": True}, {"id": note["id"]}]
        addressed = {"remote_scope": scope, "recipient": recipient}
        peer("relay-review-send", remote_scope=scope, recipient=sender, selection=selection, success=False)
        authority("relay-review-send", **addressed, selection=[{"id": doc["id"], "title": "Altered"}], success=False)

        def review_fields(review):
            return {key: review[key] for key in ("batch_sha256", "reviewed_ms", "review_token")}

        def send(records, **checks):
            review = authority("relay-review-send", **addressed, selection=records)
            fields = {**addressed, **review_fields(review), "selection": records,
                      "batch_id": review["batch_id"], "confirmed": True}
            if checks:
                authority("relay-send", **{**fields, **checks}, success=False)
            return authority("relay-send", **fields)

        def receive(envelope):
            preview = peer("relay-review-receive", remote_scope=scope, envelope=envelope)
            receipt = peer("relay-receive", remote_scope=scope, envelope=envelope,
                           **review_fields(preview), confirmed=True)
            return preview, receipt

        def acknowledge(receipt):
            return authority("relay-ack", **addressed, envelope=receipt["acknowledgement"], confirmed=True)

        stale = authority("relay-review-send", **addressed, selection=selection)
        stale_request = {**addressed, **review_fields(stale), "batch_id": stale["batch_id"],
                         "selection": selection, "confirmed": True}
        authority("compartment-policy", compartment=scope, export_restrictions=["relay"], confirmed=True)
        authority("relay-review-send", **addressed, selection=selection, success=False)
        authority("relay-send", **stale_request, success=False)
        authority("compartment-policy", compartment=scope, export_restrictions=[], confirmed=True)
        authority("relay-send", **stale_request, success=False)
        first = send(selection, review_token="0" * 64)
        batch = first["envelope"]
        self.assertEqual(first["sequence"], 1)
        self.assertNotIn(original_text, json.dumps(batch))
        self.assertNotIn(scope, json.dumps(batch))
        self.assertEqual(authority("relay-outbox", **addressed, confirmed=True), first)
        authority("relay-review-send", **addressed, selection=selection, success=False)
        authority("compartment-lock", compartment=scope)
        authority("compartment-unlock", compartment=scope)
        authority("relay-outbox", **addressed, confirmed=True, success=False)
        authority("compartment-policy", compartment=scope, export_restrictions=["relay"], confirmed=True)
        authority("relay-outbox", **addressed, confirmed=True, success=False)
        ciphertext = batch["ciphertext"]
        altered = ("A" if ciphertext[0] != "A" else "B") + ciphertext[1:]
        peer("relay-review-receive", remote_scope=scope, envelope={**batch, "ciphertext": altered}, success=False)

        first_preview = peer("relay-review-receive", remote_scope=scope, envelope=batch)
        self.assertEqual(first_preview["compartment"], target)
        self.assertEqual(first_preview["target_classifications"], [0, 0])
        peer("compartment-lock", compartment=target)
        peer("relay-receive", remote_scope=scope, envelope=batch, confirmed=True,
             **review_fields(first_preview), success=False)
        peer("compartment-unlock", compartment=target)
        peer("relay-receive", remote_scope=scope, envelope=batch, confirmed=True,
             **review_fields(first_preview), success=False)
        preview, receipt = receive(batch)
        self.assertEqual(preview["new_records"], 2)
        self.assertEqual(receipt["batch_sha256"], first["batch_sha256"])
        copied = receipt["records"][0]["id"]
        recorded = peer("inspect", compartment=target, id=copied, include_model=True)
        self.assertEqual(recorded["object"]["sha256"], doc["object"]["sha256"])
        self.assertEqual(recorded["information_origin"], "relay-import")
        self.assertEqual(peer("inspect", compartment=target, id=receipt["records"][1]["id"])["refs"], [copied])
        peer("inspect", compartment=local_other, id=copied, success=False)
        events = peer("activity-verify")["entries"]
        self.assertEqual(peer("relay-receive", remote_scope=scope, envelope=batch, confirmed=True), receipt)
        self.assertEqual(peer("activity-verify")["entries"], events)

        backup = self.location / "backup"
        backup.mkdir(mode=0o700)
        authority("backup-create", destination=str(backup))
        restored = partial(self.call, home=self.location / "restored")
        restored("backup-restore", source=str(backup))
        restored("relay-resume", **trusted)
        restored("relay-outbox", **addressed, confirmed=True, success=False)

        self.assertTrue(acknowledge(receipt)["acknowledged"])
        self.assertTrue(acknowledge(receipt)["acknowledged"])
        authority("relay-outbox", **addressed, confirmed=True, success=False)
        authority("relay-review-delete", **addressed, ids=[note["id"]], success=False)
        authority("inspect", compartment=scope, id=note["id"])
        authority("compartment-policy", compartment=scope, export_restrictions=[], confirmed=True)
        added = authority("record-revise", compartment=scope, id=note["id"], title="Later annotation",
                          body="Keep the original reference.")
        second = send([*selection, {"id": added["id"]}])
        self.assertEqual(second["sequence"], 2)
        preview, receipt2 = receive(second["envelope"])
        self.assertEqual(preview["new_records"], 1)
        head = peer("inspect", compartment=target, id=receipt2["records"][0]["id"])
        self.assertEqual(head["refs"], [copied, receipt["records"][1]["id"]])
        self.assertEqual(head["previous_revision"], receipt["records"][1]["id"])
        self.assertEqual(preview["lineage"], {added["id"]: note["id"]})
        peer("relay-review-receive", remote_scope=scope, envelope=batch, success=False)
        acknowledge(receipt2)
        sibling = authority("record-revise", compartment=scope, id=note["id"], title="Parallel annotation",
                            body="Retain the earlier measurement.", classification=1)
        third = send([*selection, {"id": sibling["id"]}])
        preview, receipt3 = receive(third["envelope"])
        self.assertEqual(preview["conflicting_parents"], [note["id"]])
        self.assertEqual(receipt3["conflicting_parents"], [note["id"]])
        for branch in (receipt2["records"][0], receipt3["records"][0]):
            self.assertEqual(peer("inspect", compartment=target, id=branch["id"])["previous_revision"],
                             receipt["records"][1]["id"])
        acknowledge(receipt3)

        local_branches = sorted([added["id"], sibling["id"]])
        remote_branches = [receipt2["records"][0]["id"], receipt3["records"][0]["id"]]
        proposal = {"remote_scope": scope, "parents": local_branches, "title": "Reconciled annotation",
                    "body": "Preserve the earlier measurement and its original reference.", "classification": 0}
        peer("relay-review-reconcile", **{**proposal, "parents": remote_branches}, success=False)
        authority("relay-review-reconcile", **{**proposal, "parents": [note["id"], sibling["id"]]}, success=False)
        review = self.named_relay("review-reconcile", **proposal)
        self.assertEqual(review["proposal"]["classification"], 1)
        self.assertEqual(review["proposal"]["parents"], local_branches)
        self.assertEqual(set(review["proposal"]["refs"]), {*local_branches, note["id"], doc["id"]})
        fields = {**proposal, **review_fields(review), "confirmed": True}
        authority("relay-reconcile", **{**fields, "body": "Different text"}, success=False)
        authority("relay-reconcile", **{**fields, "confirmed": False}, success=False)
        merged = self.named_relay("reconcile", **fields)
        authority("relay-reconcile", **fields, success=False)
        resolved = authority("inspect", compartment=scope, id=merged["id"], include_model=True)
        self.assertEqual(resolved["model"]["revision"]["parent_version_ids"], local_branches)
        versions = authority("visualization", compartment=scope, dataset="versions", record=merged["id"])
        links = [(e["from"], e["to"]) for e in versions["edges"]]
        for parent in local_branches:
            self.assertIn((merged["id"], parent), links)
        merged_batch = send([*selection, {"id": added["id"]}, {"id": sibling["id"]}, {"id": merged["id"]}])
        review, imported = receive(merged_batch["envelope"])
        self.assertEqual(review["lineage"][merged["id"]], local_branches)
        self.assertEqual(review["conflicting_parents"], [])
        imported_record = peer("inspect", compartment=target, id=imported["records"][0]["id"], include_model=True)
        self.assertEqual(set(imported_record["model"]["revision"]["parent_version_ids"]), set(remote_branches))
        self.assertEqual(imported_record["classification"], 1)
        self.assertEqual(imported_record["body"], proposal["body"])
        self.assertEqual(imported_record["details"]["relay"]["merge_origin"], local_branches[1])
        acknowledge(imported)
        print("Reviewed reconciliation preserved both scoped revision parents across Relay", flush=True)

        protected = {**addressed, "ids": [doc["id"]]}
        blocked_source = self.named_relay("review-delete", **protected)
        self.assertEqual(blocked_source["blocked_ids"], [doc["id"]])
        authority("relay-send-delete", **protected, **review_fields(blocked_source), confirmed=True, success=False)

        disposable = authority("import-text", compartment=scope, classification=0, title="Disposable record",
                               source="Tombstone search marker caravanfalcon.")
        disputed = authority("record-add", compartment=scope, kind="note", title="Disputed record",
                            body="Retain any concurrent local evidence.")
        deletion = {**addressed, "ids": [disposable["id"]]}
        authority("relay-review-delete", **deletion, success=False)
        sent = send([{"id": disposable["id"], "include_original": True}, {"id": disputed["id"]}])
        _, copied_for_deletion = receive(sent["envelope"])
        authority("relay-review-delete", **deletion, success=False)
        acknowledge(copied_for_deletion)
        copies = {entry["title"]: entry["id"] for entry in copied_for_deletion["records"]}
        peer("index-rebuild", compartment=target, confirmed=True)
        deleted_doc = copies["Disposable record"]
        peer("inspect", compartment=target, id=deleted_doc)
        self.assertEqual([hit["id"] for hit in peer("search", compartment=target, query="caravanfalcon")["hits"]],
                         [deleted_doc])
        preview = self.named_relay("review-delete", **deletion)
        self.assertEqual(preview["ids"], [disposable["id"]])
        self.assertEqual(preview["blocked_ids"], [])
        self.call("relay-send-delete", **{**deletion, "ids": [disputed["id"]]},
                  **review_fields(preview), confirmed=True, success=False)
        tombstone = self.named_relay("send-delete", **deletion, **review_fields(preview), confirmed=True)
        authority("inspect", compartment=scope, id=disposable["id"], success=False)
        self.assertNotIn(disposable["id"], json.dumps(tombstone))
        self.assertEqual(authority("relay-outbox", **addressed, confirmed=True), tombstone)
        issued = {"remote_scope": scope, "envelope": tombstone["envelope"]}
        peer("relay-review-receive", **{**issued, "remote_scope": local_other}, success=False)
        receipt_preview = peer("relay-review-receive", **issued)
        self.assertEqual(receipt_preview["ids"], [deleted_doc])
        before_delete = peer("activity-verify")["entries"]
        receipt = peer("relay-receive", **issued, **review_fields(receipt_preview), confirmed=True)
        self.assertEqual(receipt["deleted"], [deleted_doc])
        self.assertEqual(peer("relay-receive", **issued, confirmed=True), receipt)
        self.assertEqual(peer("activity-verify")["entries"], before_delete + 1)
        peer("inspect", compartment=target, id=deleted_doc, success=False)
        self.assertEqual(peer("search", compartment=target, query="caravanfalcon")["hits"], [])
        acknowledge(receipt)
        absent = self.named_relay("review-delete", **deletion)
        self.assertEqual(absent["ids"], [])
        retry = self.named_relay("send-delete", **deletion, **review_fields(absent), confirmed=True)
        _, already_absent = receive(retry["envelope"])
        self.assertEqual(already_absent["already_absent"], [deleted_doc])
        self.assertEqual(already_absent["deleted"], [])
        acknowledge(already_absent)
        before_conflict = {**addressed, "ids": [disputed["id"]]}
        preview = self.named_relay("review-delete", **before_conflict)
        pending = self.named_relay("send-delete", **before_conflict, **review_fields(preview), confirmed=True)
        disputed_id = copies["Disputed record"]
        issued = {"remote_scope": scope, "envelope": pending["envelope"]}
        before_edit = peer("relay-review-receive", **issued)
        local_edit = peer("record-revise", compartment=target, id=disputed_id, body="New local finding")
        peer("relay-receive", **issued, **review_fields(before_edit), confirmed=True, success=False)
        blocked = peer("relay-review-receive", **issued)
        self.assertEqual(blocked["blocked_ids"], [disputed_id])
        peer("relay-receive", **issued, **review_fields(blocked), confirmed=True, success=False)
        retain = {"deletion_resolution": "retain"}
        peer("relay-receive", **issued, **review_fields(blocked), **retain, confirmed=True, success=False)
        retain_preview = peer("relay-review-receive", **issued, **retain)
        kept = peer("relay-receive", **issued, **review_fields(retain_preview), **retain, confirmed=True)
        self.assertEqual(kept["retained"], [disputed_id])
        self.assertEqual(kept["conflicting_ids"], [disputed_id])
        self.assertEqual(peer("inspect", compartment=target, id=local_edit["id"])["body"], "New local finding")
        acknowledge(kept)
        print("Reviewed Relay tombstones deleted matched versions and retained concurrent edits", flush=True)

        office = integration.office_bundle("docx", [("word/document.xml", integration.word_document(
            "The fictional relay inspection found a stable pressure reading."))])
        upload = {"filename": "inspection.docx", "source": base64.b64encode(office).decode(),
                  "title": "Inspection original", "classification": 0}
        original = authority("import-selected-file", compartment=scope, **upload)
        local_original = peer("import-selected-file", compartment=target, **upload)
        batch = send([{"id": original["id"]}])
        _, projection = receive(batch["envelope"])
        copy_id = projection["records"][0]["id"]
        copy = peer("inspect", compartment=target, id=copy_id)
        self.assertEqual(copy["details"]["relay"]["sender_signing_key"], source["signing_key"])
        digest = hashlib.sha256(office).hexdigest()
        self.assertEqual(copy["details"]["relay"]["source_sha256"], digest)
        self.assertNotEqual(copy["object"]["sha256"], digest)
        claim = peer("record-add", compartment=target, kind="claim", title="Inspection corroboration",
                     details={"support": [local_original["id"], copy_id]})
        assessed = peer("claim-assess", compartment=target, id=claim["id"])
        self.assertEqual(len(assessed["support_groups"]), 2)
        self.assertEqual(assessed["source_lineage_counts"], {"supporting": 1, "contradicting": 0, "shared": 0})
        self.assertEqual(assessed["independence"], "unverified")
        self.assertTrue(acknowledge(projection)["acknowledged"])

        authority("compartment-policy", compartment=scope, classification=1)
        conflict = send([selection[0]])
        peer("relay-review-receive", remote_scope=scope, envelope=conflict["envelope"], success=False)
        self.assertEqual(peer("storage-validate")["objects_verified"], 3)

        changed = authority("relay-publish", expected_previous=group["membership_sha256"], confirmed=True,
                            members={**members, recipient: {"card": device, "grants": {scope: "write"}}})
        peer("relay-accept", envelope=authority("relay-envelope", recipient=recipient, confirmed=True), confirmed=True)
        peer("relay-review-receive", remote_scope=scope, envelope=conflict["envelope"], success=False)
        authority("relay-publish", expected_previous=changed["membership_sha256"],
                  members={sender: members[sender]}, confirmed=True)
        authority("relay-review-send", **addressed, selection=selection, success=False)
        self.assertTrue(authority("protection-status")["offline"])
        self.assertTrue(peer("protection-status")["offline"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
