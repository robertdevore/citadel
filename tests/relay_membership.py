"""Exercise signed Relay membership on independently initialized local vaults."""
import json
import os
import subprocess
import unittest
from functools import partial

import integration


class RelayMembershipTests(unittest.TestCase):
    setUp = integration.CitadelTests.setUp
    call = integration.CitadelTests.call

    def test_authenticated_membership_and_revocation(self):
        authority = self.call
        self.assertFalse(authority("relay-status")["configured"])
        authority("relay-initialize", role="authority", confirmed=False, success=False)
        local = authority("relay-initialize", role="authority", confirmed=True)
        courier = authority("courier-identity")
        self.assertNotEqual(local["device"]["signing_key"], courier["signing_key"])
        self.assertNotEqual("x25519:" + local["device"]["exchange_key"], courier["destination"])
        authority("offline-set", confirmed=True, offline=True)

        def initialize_peer(name):
            home = self.location / name
            client = partial(self.call, home=home)
            vault = client("vault-create", name=f"Synthetic {name}")["vault"]
            client = partial(client, vault=vault)
            client("offline-set", confirmed=True, offline=True)
            command = subprocess.run([integration.REPO / "citadel", "--json", "relay", "initialize", "--stdin"],
                                     input=json.dumps({"vault": vault, "passphrase": integration.PASSWORD, "role": "device",
                                                       "confirmed": True}) + "\n",
                                     env={**os.environ, "CITADEL_HOME": str(home)}, capture_output=True, text=True,
                                     check=True, timeout=20)
            return client, json.loads(command.stdout)["result"]["device"]

        peer, card = initialize_peer("receiver")
        other, other_card = initialize_peer("secondary")
        target = card["fingerprint"]
        secondary = other_card["fingerprint"]
        members = {target: {"card": card, "grants": {self.scope: "write"}},
                   secondary: {"card": other_card, "grants": {self.other: "read"}}}
        altered = {**card, "proof": "0" * 128}
        authority("relay-publish", expected_previous="genesis",
                  members={**members, target: {"card": altered, "grants": {self.scope: "write"}}},
                  confirmed=True, success=False)
        authority("compartment-lock", compartment=self.other)
        authority("relay-publish", expected_previous="genesis", members=members, confirmed=True, success=False)
        authority("compartment-unlock", compartment=self.other)
        first = authority("relay-publish", expected_previous="genesis", members=members, confirmed=True)
        canonical = first["membership_sha256"]
        key = first["membership"]["authority_key"]
        self.assertNotEqual(key, local["device"]["signing_key"])
        self.assertEqual(first["membership"]["epochs"], {self.scope: 1, self.other: 1})
        prompt = {"trusted_authority": key, "trusted_membership_sha256": canonical, "confirmed": True}
        primary_envelope = authority("relay-envelope", recipient=target, confirmed=True)
        secondary_envelope = authority("relay-envelope", recipient=secondary, confirmed=True)
        self.assertNotIn(self.scope, json.dumps(primary_envelope))
        self.assertNotIn(self.other, json.dumps(primary_envelope))
        self.assertNotIn("members", primary_envelope)
        self.assertNotEqual(primary_envelope, authority("relay-envelope", recipient=target, confirmed=True))
        peer("relay-accept", envelope=primary_envelope, confirmed=True, success=False)
        peer("relay-accept", envelope=primary_envelope, **{**prompt, "trusted_authority": "0" * 64}, success=False)
        peer("relay-accept", envelope=primary_envelope,
             **{**prompt, "trusted_membership_sha256": "0" * 64}, success=False)
        peer("relay-accept", envelope=secondary_envelope, **prompt, success=False)
        ciphertext = primary_envelope["ciphertext"]
        changed = ("A" if ciphertext[0] != "A" else "B") + ciphertext[1:]
        peer("relay-accept", envelope={**primary_envelope, "ciphertext": changed}, **prompt, success=False)
        self.assertEqual(peer("relay-accept", envelope=primary_envelope, **prompt)["device_grants"], {self.scope: "write"})
        self.assertEqual(other("relay-accept", envelope=secondary_envelope, **prompt)["device_grants"], {self.other: "read"})
        before = peer("activity-verify")["entries"]
        self.assertEqual(peer("relay-accept", envelope=primary_envelope, confirmed=True)["membership_sha256"], canonical)
        self.assertEqual(peer("activity-verify")["entries"], before)
        peer("relay-publish", expected_previous=canonical, members=members, confirmed=True, success=False)

        authority("relay-challenge", recipient=target, scope=self.other, access="read", confirmed=True, success=False)
        authority("relay-challenge", recipient=secondary, scope=self.other, access="write", confirmed=True, success=False)
        challenge = authority("relay-challenge", recipient=target, scope=self.scope, access="write", confirmed=True)
        other("relay-prove-device", challenge=challenge, confirmed=True, success=False)
        peer("relay-prove-device", challenge={**challenge, "access": "read"}, confirmed=True, success=False)
        proof = peer("relay-prove-device", challenge=challenge, confirmed=True)
        authority("relay-verify-device", **{**proof, "proof": "0" * 128}, confirmed=True, success=False)
        self.assertTrue(authority("relay-verify-device", **proof, confirmed=True)["verified"])
        authority("relay-verify-device", **proof, confirmed=True, success=False)
        before_lock = authority("relay-challenge", recipient=target, scope=self.scope, access="read", confirmed=True)
        before_lock_proof = peer("relay-prove-device", challenge=before_lock, confirmed=True)
        authority("vault-lockdown", confirmed=True)
        authority("vault-unlock", confirmed=True)
        authority("relay-verify-device", **before_lock_proof, confirmed=True, success=False)
        stale = authority("relay-challenge", recipient=target, scope=self.scope, access="read", confirmed=True)
        stale_proof = peer("relay-prove-device", challenge=stale, confirmed=True)

        backup = self.location / "backup"
        backup.mkdir(mode=0o700)
        authority("backup-create", destination=str(backup))
        restored = partial(self.call, home=self.location / "restored-authority")
        restored("backup-restore", source=str(backup))
        self.assertEqual(restored("relay-status")["membership_sha256"], canonical)
        self.assertTrue(restored("relay-status")["requires_membership_confirmation"])
        restored("relay-publish", expected_previous=canonical, members=members, confirmed=True, success=False)
        restored("relay-resume", **{**prompt, "trusted_membership_sha256": "0" * 64}, success=False)
        restored("relay-resume", **prompt)
        restored("relay-verify-device", **stale_proof, confirmed=True, success=False)
        downgraded = {**members, target: {"card": card, "grants": {self.scope: "read"}}}
        second = authority("relay-publish", expected_previous=canonical, members=downgraded, confirmed=True)
        self.assertEqual(second["membership"]["epochs"], {self.scope: 2, self.other: 1})
        authority("relay-verify-device", **stale_proof, confirmed=True, success=False)
        authority("relay-challenge", recipient=target, scope=self.scope, access="write", confirmed=True, success=False)
        second_envelope = authority("relay-envelope", recipient=target, confirmed=True)
        third = authority("relay-publish", expected_previous=second["membership_sha256"],
                          members={target: downgraded[target]}, confirmed=True)
        self.assertEqual(third["membership"]["epochs"], {self.scope: 2, self.other: 2})
        authority("relay-envelope", recipient=secondary, confirmed=True, success=False)
        authority("relay-challenge", recipient=secondary, scope=self.other, access="read", confirmed=True, success=False)
        authority("relay-publish", expected_previous=canonical, members=members, confirmed=True, success=False)
        third_envelope = authority("relay-envelope", recipient=target, confirmed=True)
        peer("relay-accept", envelope=third_envelope, confirmed=True, success=False)
        fork = restored("relay-publish", expected_previous=canonical,
                        members={target: members[target]}, confirmed=True)
        self.assertEqual(fork["membership"]["authority_key"], key)
        self.assertNotEqual(fork["membership_sha256"], second["membership_sha256"])
        forked = restored("relay-envelope", recipient=target, confirmed=True)
        self.assertEqual(peer("relay-accept", envelope=second_envelope, confirmed=True)["device_grants"], {self.scope: "read"})
        peer("relay-accept", envelope=forked, confirmed=True, success=False)
        peer("relay-accept", envelope=primary_envelope, confirmed=True, success=False)
        accepted = peer("relay-accept", envelope=third_envelope, confirmed=True)
        self.assertEqual(accepted["membership_sha256"], third["membership_sha256"])
        fresh = authority("relay-challenge", recipient=target, scope=self.scope, access="read", confirmed=True)
        fresh_proof = peer("relay-prove-device", challenge=fresh, confirmed=True)
        authority("compartment-lock", compartment=self.scope)
        authority("relay-verify-device", **fresh_proof, confirmed=True, success=False)
        self.assertNotIn(secondary, accepted["membership"]["members"])
        self.assertEqual(other("relay-status")["membership_sha256"], canonical)
        self.assertTrue(authority("protection-status")["offline"])
        self.assertTrue(authority("activity-verify")["verified"])
        for path in (self.home / self.vault).rglob("*"):
            if path.is_file():
                self.assertNotIn(key.encode(), path.read_bytes())
                self.assertNotIn(target.encode(), path.read_bytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)
