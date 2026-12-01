"""Verify reviewed record exchange, retries and immutable conflicts on local Relay peers."""
import json
import unittest
from functools import partial

import integration


class RelayTransferTests(unittest.TestCase):
    setUp = integration.CitadelTests.setUp
    call = integration.CitadelTests.call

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
                            body="Retain the earlier measurement.")
        third = send([*selection, {"id": sibling["id"]}])
        preview, receipt3 = receive(third["envelope"])
        self.assertEqual(preview["conflicting_parents"], [note["id"]])
        self.assertEqual(receipt3["conflicting_parents"], [note["id"]])
        for branch in (receipt2["records"][0], receipt3["records"][0]):
            self.assertEqual(peer("inspect", compartment=target, id=branch["id"])["previous_revision"],
                             receipt["records"][1]["id"])
        acknowledge(receipt3)
        authority("compartment-policy", compartment=scope, classification=1)
        conflict = send([selection[0]])
        peer("relay-review-receive", remote_scope=scope, envelope=conflict["envelope"], success=False)
        self.assertEqual(peer("storage-validate")["objects_verified"], 1)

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
