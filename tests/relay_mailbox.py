"""Exercise actual HTTP transport and a restart of an opaque Relay mailbox."""
import http.client
import json
import os
from pathlib import Path
import select
import signal
import socket
import subprocess
import sys
import time
import unittest
from contextlib import closing
from functools import partial

import integration

LAUNCHER = Path(os.environ.get("CITADEL_MAILBOX_TEST_LAUNCHER", integration.REPO / "citadel")).resolve()


class RelayMailboxTests(unittest.TestCase):
    setUp = integration.CitadelTests.setUp

    def call(self, *args, **kwargs):
        return integration.CitadelTests.call(self, *args, executable=LAUNCHER, **kwargs)

    def test_signed_mailbox_delivery_survives_process_death(self):
        authority = self.call
        source = authority("relay-initialize", role="authority", confirmed=True)["device"]
        peer = partial(self.call, home=self.location / "receiver")
        remote_vault = peer("vault-create", name="Synthetic receiver")["vault"]
        peer = partial(peer, vault=remote_vault)
        receiver_scope = peer("compartment-create", name="Approved receiver scope", classification=1)["id"]
        destination = peer("relay-initialize", role="device", confirmed=True)["device"]
        sender, recipient = source["fingerprint"], destination["fingerprint"]
        members = {sender: {"card": source, "grants": {self.scope: "write"}},
                   recipient: {"card": destination, "grants": {self.scope: "read"}}}
        membership = authority("relay-publish", members=members, expected_previous="genesis", confirmed=True)
        enrollment = authority("relay-envelope", recipient=recipient, confirmed=True)
        peer("relay-accept", envelope=enrollment, trusted_authority=membership["membership"]["authority_key"],
             trusted_membership_sha256=membership["membership_sha256"], confirmed=True)
        authority("relay-bind", remote_scope=self.scope, compartment=self.scope, confirmed=True)
        peer("relay-bind", remote_scope=self.scope, compartment=receiver_scope, confirmed=True)
        for client in (authority, peer):
            client("offline-set", offline=True, confirmed=True)

        root = self.location / "mailbox"
        root.mkdir(mode=0o700)
        unused_vaults = self.location / "mailbox-has-no-vaults"
        environment = {**os.environ, "CITADEL_RELAY_HOME": str(root), "CITADEL_HOME": str(unused_vaults)}
        launcher = LAUNCHER

        def configure(devices, version, ok=True):
            command = subprocess.run([launcher, "relay-mailbox-configure", "--stdin"],
                                     input=json.dumps({"devices": devices, "expected_revision": version,
                                                       "confirmed": True}) + "\n",
                                     env=environment, capture_output=True, text=True, timeout=10)
            payload = json.loads(command.stdout)
            self.assertEqual(payload["ok"], ok, (payload, command.stderr))
            self.assertEqual(command.returncode == 0, ok)
            return payload.get("result")

        configured = configure({sender: source, recipient: destination}, 0)
        audience = configured["audience"]
        configure({}, 0, ok=False)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]

        def stop(process):
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
            process.communicate(timeout=10)

        def start():
            process = subprocess.Popen([launcher, "relay-mailbox-serve", str(port)], stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, env=environment, start_new_session=True)
            self.addCleanup(stop, process)
            self.assertTrue(select.select([process.stdout], [], [], 10)[0])
            output = json.loads(process.stdout.readline())
            self.assertTrue(output["ok"], output)
            for _ in range(40):
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        return process
                except OSError:
                    time.sleep(0.05)
            self.fail("Relay mailbox did not bind")

        process = start()
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            second_port = probe.getsockname()[1]
        concurrent = subprocess.run([launcher, "relay-mailbox-serve", str(second_port)], env=environment,
                                    capture_output=True, text=True, timeout=10)
        self.assertNotEqual(concurrent.returncode, 0)

        def post(data, expected=200, **headers):
            with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=10)) as connection:
                connection.request("POST", "/relay/v1", json.dumps(data),
                                   {"Content-Type": "application/json", **headers})
                response = connection.getresponse()
                payload = json.loads(response.read())
            self.assertEqual(response.status, expected, payload)
            self.assertEqual(payload["ok"], expected == 200)
            return payload.get("result")

        def challenge(actor):
            return post({"operation": "challenge", "actor": actor})

        def sign(client, actor, op, argument, **extra):
            fields = extra.pop("challenge", None) or challenge(actor)
            return client("relay-mailbox-sign", remote_scope=self.scope, confirmed=True, challenge=fields,
                          mailbox_operation=op, argument=argument, trusted_audience=extra.pop("audience", audience),
                          **extra)

        def perform(client, actor, op, argument):
            return post(sign(client, actor, op, argument))

        post({"operation": "challenge", "actor": sender}, expected=403, Origin="http://127.0.0.1")
        post({"operation": "challenge", "actor": "0" * 64}, expected=400)
        sign(authority, sender, "list", {}, audience="0" * 24, success=False)
        marker = "Synthetic report about blue calibration wafers."
        note = authority("record-add", kind="note", title="Portable note", body=marker)
        options = {"remote_scope": self.scope, "recipient": recipient, "selection": [{"id": note["id"]}]}
        preview = authority("relay-review-send", **options)

        def approval(data):
            return {key: data[key] for key in ("batch_sha256", "reviewed_ms", "review_token")}

        sent = authority("relay-send", **options, batch_id=preview["batch_id"], **approval(preview), confirmed=True)
        envelope = sent["envelope"]
        command = sign(authority, sender, "put", {"envelope": envelope})
        sign(authority, sender, "put", {"envelope": {**envelope, "signature": "0" * 128}}, success=False)
        post({**command, "operation": "list", "argument": {}}, expected=400)
        upload = json.dumps(command).encode()
        with socket.create_connection(("127.0.0.1", port), timeout=5) as interrupted:
            headers = (f"POST /relay/v1 HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                       f"Content-Type: application/json\r\nContent-Length: {len(upload)}\r\n\r\n")
            interrupted.sendall(headers.encode() + upload[:len(upload) // 2])
        self.assertEqual(perform(peer, recipient, "list", {})["ids"], [])
        delivered = post(command)
        identifier = delivered["id"]
        self.assertTrue(delivered["stored"])
        post(command, expected=400)
        self.assertFalse(perform(authority, sender, "put", {"envelope": envelope})["stored"])
        self.assertEqual(perform(authority, sender, "list", {})["ids"], [])
        post(sign(authority, sender, "get", {"id": identifier}), expected=400)
        self.assertEqual(perform(peer, recipient, "list", {})["ids"], [identifier])
        signed_before_restart = sign(peer, recipient, "get", {"id": identifier})

        stop(process)
        start()
        post(signed_before_restart, expected=400)
        fetched = perform(peer, recipient, "get", {"id": identifier})["envelope"]
        self.assertEqual(fetched, envelope)
        for path in root.glob("*.json"):
            disk = path.read_bytes()
            self.assertNotIn(marker.encode(), disk)
            self.assertNotIn(self.scope.encode(), disk)
        self.assertFalse(unused_vaults.exists())

        incoming = {"remote_scope": self.scope, "envelope": fetched}
        review = peer("relay-review-receive", **incoming)
        receipt = peer("relay-receive", **incoming, **approval(review), confirmed=True)
        self.assertEqual(peer("inspect", compartment=receiver_scope, id=receipt["records"][0]["id"])["body"], marker)
        ack = perform(peer, recipient, "put", {"envelope": receipt["acknowledgement"]})
        returned = perform(authority, sender, "get", {"id": ack["id"]})
        self.assertTrue(authority("relay-ack", remote_scope=self.scope, recipient=recipient,
                                  envelope=returned["envelope"], confirmed=True)["acknowledged"])
        self.assertTrue(perform(peer, recipient, "remove", {"id": identifier})["removed"])
        self.assertFalse(perform(peer, recipient, "remove", {"id": identifier})["removed"])
        self.assertTrue(perform(authority, sender, "remove", {"id": ack["id"]})["removed"])
        local_client = [sys.executable, launcher.parent / "scripts/relay-mailbox-client.py", str(port)]
        request = json.dumps({"vault": remote_vault, "passphrase": integration.PASSWORD,
                              "remote_scope": self.scope, "trusted_audience": audience,
                              "mailbox_operation": "list", "argument": {}, "confirmed": True}) + "\n"
        client_env = {**os.environ, "CITADEL_HOME": str(self.location / "receiver")}
        blocked = subprocess.run(local_client, input=request, env=client_env, capture_output=True, text=True, timeout=15)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("Citadel is offline", blocked.stderr)
        peer("offline-set", offline=False, confirmed=True)
        listed = subprocess.run(local_client, input=request, env=client_env,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertEqual(json.loads(listed.stdout), {"ids": []})
        stale = sign(peer, recipient, "list", {})
        updated = configure({sender: source}, 1)
        self.assertEqual(updated["audience"], audience)
        post(stale, expected=400)
        post({"operation": "challenge", "actor": recipient}, expected=400)
        renewed = authority("relay-review-send", **options)
        queued = authority("relay-send", **options, batch_id=renewed["batch_id"], **approval(renewed), confirmed=True)
        post(sign(authority, sender, "put", {"envelope": queued["envelope"]}), expected=400)
        self.assertEqual(authority("relay-outbox", remote_scope=self.scope, recipient=recipient, confirmed=True), queued)
        self.assertTrue(authority("protection-status")["offline"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
