"""Exercise actual HTTP transport and a restart of an opaque Relay mailbox."""
import http.client
import json
import os
from pathlib import Path
import select
import signal
import socket
import ssl
import subprocess
import sys
import time
import unittest
from contextlib import closing
from functools import partial

import integration

LAUNCHER = Path(os.environ.get("CITADEL_MAILBOX_TEST_LAUNCHER", integration.REPO / "citadel")).resolve()
CADDY = os.environ.get("CITADEL_MAILBOX_TEST_CADDY")
GATEWAY_CONFIG = LAUNCHER.parent / "deploy/relay.Caddyfile"


def available_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class RelayMailboxTests(unittest.TestCase):
    setUp = integration.CitadelTests.setUp

    def call(self, *args, **kwargs):
        return integration.CitadelTests.call(self, *args, executable=LAUNCHER, **kwargs)

    def gateway(self, backend):
        name = "relay.citadel.test"
        port = available_port()
        cert = self.location / "server.pem"
        key = self.location / "server-key.pem"
        for certificate, private_key, hostname in (
                (cert, key, name), (self.location / "other.pem", self.location / "other-key.pem", "other.test")):
            subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                            "-nodes", "-days", "1", "-subj", f"/CN={hostname}",
                            "-addext", f"subjectAltName=DNS:{hostname}", "-keyout", private_key, "-out", certificate],
                           check=True, capture_output=True, timeout=10)
        environment = {**os.environ, "CITADEL_RELAY_TLS_NAME": name, "CITADEL_RELAY_TLS_PORT": str(port),
                       "CITADEL_RELAY_TLS_BIND": "127.0.0.1", "CITADEL_RELAY_TLS_CERT": str(cert),
                       "CITADEL_RELAY_TLS_KEY": str(key), "CITADEL_RELAY_MAILBOX_PORT": str(backend),
                       "XDG_DATA_HOME": str(self.location / "caddy-data"),
                       "XDG_CONFIG_HOME": str(self.location / "caddy-config")}
        process = subprocess.Popen([CADDY, "run", "--adapter", "caddyfile", "--config",
                                    GATEWAY_CONFIG],
                                   env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

        def stop():
            if process.poll() is None:
                process.terminate()
            try:
                process.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()

        self.addCleanup(stop)
        context = ssl.create_default_context(cafile=str(cert))
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        for _ in range(50):
            if process.poll() is not None:
                self.fail(process.stderr.read().decode())
            try:
                with context.wrap_socket(socket.create_connection(("127.0.0.1", port), timeout=0.2),
                                         server_hostname=name) as probe:
                    self.assertEqual(probe.version(), "TLSv1.3")
                    return name, port, cert, context
            except OSError:
                time.sleep(0.05)
        self.fail("TLS gateway did not bind")

    def assert_wrong_tls_name_rejected(self, client, request, environment):
        # Present the trusted certificate regardless of SNI to exercise client-side name verification.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.location / "server.pem", self.location / "server-key.pem")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            listener.settimeout(10)
            command = list(client)
            command[2] = str(listener.getsockname()[1])
            command[4] = "incorrect.citadel.test"
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, env=environment) as process:
                process.stdin.write(request)
                process.stdin.close()
                try:
                    raw, _ = listener.accept()
                    with raw:
                        raw.settimeout(5)
                        with self.assertRaises(ssl.SSLError):
                            context.wrap_socket(raw, server_side=True).close()
                    self.assertNotEqual(process.wait(timeout=5), 0)
                    self.assertIn("TLS certificate verification failed", process.stderr.read())
                finally:
                    if process.poll() is None:
                        process.kill()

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
        membership = authority("relay-publish", members=members, expected_previous="genesis",
                               enable_content_keys=True, confirmed=True)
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
        port = available_port()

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
        second_port = available_port()
        concurrent = subprocess.run([launcher, "relay-mailbox-serve", str(second_port)], env=environment,
                                    capture_output=True, text=True, timeout=10)
        self.assertNotEqual(concurrent.returncode, 0)

        endpoint = self.gateway(port) if CADDY else None
        if endpoint:
            name, tls_port, cert, _ = endpoint
            old_tls = ssl.create_default_context(cafile=str(cert))
            old_tls.maximum_version = ssl.TLSVersion.TLSv1_2
            with socket.create_connection(("127.0.0.1", tls_port), timeout=5) as raw:
                with self.assertRaises(ssl.SSLError):
                    old_tls.wrap_socket(raw, server_hostname=name).close()

        def connect():
            if endpoint is None:
                return http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            name, tls_port, _, context = endpoint
            connection = http.client.HTTPSConnection(name, tls_port, context=context, timeout=10)
            connection._create_connection = lambda _, timeout, source: socket.create_connection(
                ("127.0.0.1", tls_port), timeout, source)
            return connection

        def post(data, expected=200, path="/relay/v1", **headers):
            with closing(connect()) as connection:
                connection.request("POST", path, json.dumps(data), {"Content-Type": "application/json", **headers})
                response = connection.getresponse()
                body = response.read()
            self.assertEqual(response.status, expected, body)
            if response.getheader("Content-Type", "").split(";")[0] != "application/json":
                self.assertNotEqual(expected, 200)
                return None
            payload = json.loads(body)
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
        if endpoint:
            post({}, expected=404, path="/")
            post({}, expected=403, Upgrade="websocket")
            post({"object": "x" * 140000}, expected=413)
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
        self.assertEqual(envelope["format"], "citadel-relay-transfer/v2")
        self.assertIn("key_capsule", envelope)
        command = sign(authority, sender, "put", {"envelope": envelope})
        sign(authority, sender, "put", {"envelope": {**envelope, "signature": "0" * 128}}, success=False)
        post({**command, "operation": "list", "argument": {}}, expected=400)
        upload = json.dumps(command).encode()
        with closing(connect()) as connection:
            connection.connect()
            headers = (f"POST /relay/v1 HTTP/1.1\r\nHost: {connection.host}:{connection.port}\r\n"
                       f"Content-Type: application/json\r\nContent-Length: {len(upload)}\r\n\r\n")
            connection.sock.sendall(headers.encode() + upload[:len(upload) // 2])
        self.assertEqual(perform(peer, recipient, "list", {})["ids"], [])
        delivered = post(command)
        identifier = delivered["id"]
        self.assertTrue(delivered["stored"])
        post(command, expected=400)
        self.assertFalse(perform(authority, sender, "put", {"envelope": envelope})["stored"])
        self.assertEqual(perform(authority, sender, "list", {})["ids"], [])
        post(sign(authority, sender, "get", {"id": identifier}), expected=400)
        authority("compartment-policy", export_restrictions=["relay"], confirmed=True)
        sign(authority, sender, "put", {"envelope": envelope}, success=False)
        self.assertEqual(perform(peer, recipient, "list", {})["ids"], [identifier])
        signed_before_restart = sign(peer, recipient, "get", {"id": identifier})

        stop(process)
        start()
        post(signed_before_restart, expected=400)
        fetched = perform(peer, recipient, "get", {"id": identifier})["envelope"]
        self.assertEqual(fetched, envelope)
        if endpoint:
            name, tls_port, cert, _ = endpoint
            relay_client = [sys.executable, launcher.parent / "scripts/relay-mailbox-client.py", str(tls_port),
                            "--tls-name", name, "--connect-ip", "127.0.0.1", "--ca-file", cert]
            request = json.dumps({"vault": remote_vault, "passphrase": integration.PASSWORD,
                                  "remote_scope": self.scope, "trusted_audience": audience,
                                  "mailbox_operation": "get", "argument": {"id": identifier}, "confirmed": True})
            client_env = {**os.environ, "CITADEL_HOME": str(self.location / "receiver")}
            blocked = subprocess.run(relay_client, input=request, env=client_env,
                                     capture_output=True, text=True, timeout=15)
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn("Citadel is offline", blocked.stderr)
            peer("offline-set", offline=False, confirmed=True)
            untrusted = [*relay_client[:-1], self.location / "other.pem"]
            denied = subprocess.run(untrusted, input=request, env=client_env,
                                    capture_output=True, text=True, timeout=15)
            self.assertNotEqual(denied.returncode, 0)
            self.assertIn("TLS certificate verification failed", denied.stderr)
            self.assert_wrong_tls_name_rejected(relay_client, request, client_env)
            delivered = subprocess.run(relay_client, input=request, env=client_env,
                                       capture_output=True, text=True, timeout=15)
            self.assertEqual(delivered.returncode, 0, delivered.stderr)
            self.assertEqual(json.loads(delivered.stdout), {"id": identifier, "envelope": envelope})
            peer("offline-set", offline=True, confirmed=True)
        for path in root.glob("*.json"):
            disk = path.read_bytes()
            self.assertNotIn(marker.encode(), disk)
            self.assertNotIn(self.scope.encode(), disk)
        self.assertFalse(unused_vaults.exists())

        peer("compartment-policy", compartment=receiver_scope, export_restrictions=["relay"], confirmed=True)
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
        authority("compartment-policy", export_restrictions=[], confirmed=True)
        deletion = {"remote_scope": self.scope, "recipient": recipient, "ids": [note["id"]]}
        decision = authority("relay-review-delete", **deletion)
        tombstone = authority("relay-send-delete", **deletion, **approval(decision), confirmed=True)
        delivery = perform(authority, sender, "put", {"envelope": tombstone["envelope"]})
        for path in root.glob("*.mail.json"):
            self.assertNotIn(note["id"].encode(), path.read_bytes())
        fetched = perform(peer, recipient, "get", {"id": delivery["id"]})
        incoming = {"remote_scope": self.scope, "envelope": fetched["envelope"]}
        decision = peer("relay-review-receive", **incoming)
        removed = peer("relay-receive", **incoming, **approval(decision), confirmed=True)
        self.assertEqual(removed["deleted"], [receipt["records"][0]["id"]])
        ack = perform(peer, recipient, "put", {"envelope": removed["acknowledgement"]})
        returned = perform(authority, sender, "get", {"id": ack["id"]})
        self.assertTrue(authority("relay-ack", remote_scope=self.scope, recipient=recipient,
                                  envelope=returned["envelope"], confirmed=True)["acknowledged"])
        self.assertTrue(perform(peer, recipient, "remove", {"id": delivery["id"]})["removed"])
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
        peer("compartment-policy", compartment=receiver_scope, export_restrictions=["relay", "network"], confirmed=True)
        self.assertFalse(peer("protection-status")["offline"])
        self.assertTrue(peer("relay-mailbox-state", remote_scope=self.scope)["offline"])
        sign(peer, recipient, "list", {}, success=False)
        blocked = subprocess.run(local_client, input=request, env=client_env, capture_output=True, text=True, timeout=15)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("Citadel is offline", blocked.stderr)
        peer("compartment-policy", compartment=receiver_scope, export_restrictions=["relay"], confirmed=True)
        listed = subprocess.run(local_client, input=request, env=client_env,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertEqual(json.loads(listed.stdout), {"ids": []})
        stale = sign(peer, recipient, "list", {})
        updated = configure({sender: source}, 1)
        self.assertEqual(updated["audience"], audience)
        post(stale, expected=400)
        post({"operation": "challenge", "actor": recipient}, expected=400)
        later = authority("record-add", kind="note", title="Another portable note", body=marker)
        options["selection"] = [{"id": later["id"]}]
        renewed = authority("relay-review-send", **options)
        queued = authority("relay-send", **options, batch_id=renewed["batch_id"], **approval(renewed), confirmed=True)
        post(sign(authority, sender, "put", {"envelope": queued["envelope"]}), expected=400)
        self.assertEqual(authority("relay-outbox", remote_scope=self.scope, recipient=recipient, confirmed=True), queued)
        self.assertTrue(authority("protection-status")["offline"])
        if endpoint:
            print("TLS 1.3 gateway verified certificate identity, sealed delivery, and route revocation", flush=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
