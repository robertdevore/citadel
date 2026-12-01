"""Verify the keyed Relay transition and revocation across independent vaults."""
import json
import os
from pathlib import Path
import unittest
from functools import partial

import integration

LAUNCHER = Path(os.environ.get("CITADEL_KEYS_TEST_LAUNCHER", integration.REPO / "citadel")).resolve()


class RelayKeyTests(unittest.TestCase):
    setUp = integration.CitadelTests.setUp

    def call(self, *args, **kwargs):
        return integration.CitadelTests.call(self, *args, executable=LAUNCHER, **kwargs)

    def test_scope_keys_rotate_after_revocation(self):
        authority = self.call
        local = authority("relay-initialize", role="authority", confirmed=True)["device"]
        sender = local["fingerprint"]

        def make_peer(name):
            client = partial(self.call, home=self.location / name)
            vault = client("vault-create", name=f"Synthetic {name}")["vault"]
            client = partial(client, vault=vault)
            main = client("compartment-create", name="Main", classification=1)["id"]
            other = client("compartment-create", name="Other", classification=1)["id"]
            card = client("relay-initialize", role="device", confirmed=True)["device"]
            return client, main, other, card

        survivor, target, target_other, survivor_card = make_peer("survivor")
        removed, removed_target, _, removed_card = make_peer("removed")
        reader = survivor_card["fingerprint"]
        revoked = removed_card["fingerprint"]
        members = {sender: {"card": local, "grants": {self.scope: "write", self.other: "write"}},
                   reader: {"card": survivor_card, "grants": {self.scope: "read", self.other: "read"}},
                   revoked: {"card": removed_card, "grants": {self.scope: "read"}}}
        for client in (authority, survivor, removed):
            client("offline-set", offline=True, confirmed=True)

        def accept(client, fingerprint, **extra):
            sealed = authority("relay-envelope", recipient=fingerprint, confirmed=True)
            return client("relay-accept", envelope=sealed, confirmed=True, **extra)

        def approval(result):
            return {key: result[key] for key in ("batch_sha256", "reviewed_ms", "review_token")}

        def send(recipient, record, include_original=False):
            selection = [{"id": record, "include_original": include_original}]
            options = {"remote_scope": self.scope, "recipient": recipient, "selection": selection}
            review = authority("relay-review-send", **options)
            return authority("relay-send", **options, batch_id=review["batch_id"], **approval(review),
                             confirmed=True)["envelope"]

        legacy = authority("relay-publish", expected_previous="genesis", members=members, confirmed=True)
        trust = {"trusted_authority": legacy["membership"]["authority_key"],
                 "trusted_membership_sha256": legacy["membership_sha256"]}
        accept(survivor, reader, **trust)
        accept(removed, revoked, **trust)
        authority("relay-bind", remote_scope=self.scope, compartment=self.scope, confirmed=True)
        survivor("relay-bind", remote_scope=self.scope, compartment=target, confirmed=True)
        survivor("relay-bind", remote_scope=self.other, compartment=target_other, confirmed=True)
        removed("relay-bind", remote_scope=self.scope, compartment=removed_target, confirmed=True)
        previous = authority("record-add", kind="note", title="Prior epoch", body="Synthetic historic version.")
        legacy_batch = send(reader, previous["id"])
        self.assertEqual(legacy_batch["format"], "citadel-relay-transfer/v1")

        keyed = authority("relay-publish", expected_previous=legacy["membership_sha256"], members=members,
                          enable_content_keys=True, confirmed=True)
        self.assertEqual(keyed["membership"]["format"], "citadel-relay-membership/v2")
        self.assertNotIn("scope_keys", keyed)
        self.assertEqual(keyed["membership"]["epochs"], legacy["membership"]["epochs"])
        self.assertEqual(accept(survivor, reader)["membership_sha256"], keyed["membership_sha256"])
        last_removed = accept(removed, revoked)
        self.assertEqual(last_removed["device_grants"], {self.scope: "read"})
        survivor("relay-review-receive", remote_scope=self.scope, envelope=legacy_batch, success=False)
        former_for_survivor = send(reader, previous["id"])
        former_for_removed = send(revoked, previous["id"])
        removed("relay-review-receive", remote_scope=self.scope, envelope=former_for_removed)

        remaining = {device: membership for device, membership in members.items() if device != revoked}
        rotated = authority("relay-publish", expected_previous=keyed["membership_sha256"],
                            members=remaining, confirmed=True)
        old_keys = keyed["membership"]["key_commitments"]
        new_keys = rotated["membership"]["key_commitments"]
        self.assertNotEqual(old_keys[self.scope], new_keys[self.scope])
        self.assertEqual(old_keys[self.other], new_keys[self.other])
        self.assertEqual(rotated["membership"]["epochs"], {self.scope: 2, self.other: 1})
        authority("relay-publish", expected_previous=rotated["membership_sha256"], members=remaining,
                  enable_content_keys=False, confirmed=True, success=False)
        authority("relay-envelope", recipient=revoked, confirmed=True, success=False)
        authority("relay-review-send", remote_scope=self.scope, recipient=revoked,
                  selection=[{"id": previous["id"]}], success=False)
        current_text = "A synthetic measurement following Relay key rotation."
        record = authority("import-text", title="Current epoch", source=current_text)
        current = send(reader, record["id"], include_original=True)
        self.assertEqual(current["format"], "citadel-relay-transfer/v2")
        for concealed in (current_text, self.scope, new_keys[self.scope]):
            self.assertNotIn(concealed, json.dumps(current))
        survivor("relay-review-receive", remote_scope=self.scope, envelope=current, success=False)
        removed("relay-review-receive", remote_scope=self.scope, envelope=current, success=False)
        self.assertEqual(removed("relay-status")["membership_sha256"], last_removed["membership_sha256"])
        self.assertEqual(accept(survivor, reader)["membership_sha256"], rotated["membership_sha256"])
        survivor("relay-review-receive", remote_scope=self.scope, envelope=former_for_survivor, success=False)
        survivor("relay-review-receive", remote_scope=self.other, envelope=current, success=False)
        for part in ("ciphertext", "key_capsule"):
            altered = ("A" if current[part][0] != "A" else "B") + current[part][1:]
            survivor("relay-review-receive", remote_scope=self.scope, envelope={**current, part: altered},
                     success=False)
        incoming = {"remote_scope": self.scope, "envelope": current}
        review = survivor("relay-review-receive", **incoming)
        receipt = survivor("relay-receive", **incoming, **approval(review), confirmed=True)
        original = survivor("inspect", compartment=target, id=receipt["records"][0]["id"])
        self.assertEqual(original["body"], current_text)
        self.assertEqual(original["object"]["sha256"], record["object"]["sha256"])
        self.assertEqual(receipt["acknowledgement"]["format"], current["format"])
        self.assertTrue(authority("relay-ack", remote_scope=self.scope, recipient=reader,
                                  envelope=receipt["acknowledgement"], confirmed=True)["acknowledged"])
        print("Relay rotated the revoked compartment key and preserved the unaffected key", flush=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
