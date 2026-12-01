#!/usr/bin/env python3
"""Run one explicitly confirmed Relay mailbox operation."""
import argparse
import http.client
import ipaddress
import json
from contextlib import closing
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys

LAUNCHER = Path(__file__).resolve().parents[1] / "citadel"
LIMIT = 150000
HOST_LABEL = re.compile(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?")


class RelayTLSConnection(http.client.HTTPSConnection):
    def __init__(self, name, port, address, context):
        super().__init__(name, port, timeout=5, context=context)
        self.address = address
        self.tls_context = context

    def connect(self):
        raw = socket.create_connection((self.address, self.port), self.timeout)
        try:
            self.sock = self.tls_context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def citadel(operation, **fields):
    result = subprocess.run([LAUNCHER, "request"], text=True, capture_output=True, timeout=15,
                            input=json.dumps({"operation": operation, **fields}) + "\n")
    response = json.loads(result.stdout)
    if result.returncode or not response["ok"]:
        raise RuntimeError(f"Citadel rejected {operation}")
    return response["result"]


def protection_state(credentials, scope):
    state = citadel("relay-mailbox-state", **credentials, remote_scope=scope)
    if state["offline"]:
        raise RuntimeError("Citadel is offline")
    return state


def post(connect, payload):
    with closing(connect()) as connection:
        connection.request("POST", "/relay/v1", json.dumps(payload), {"Content-Type": "application/json"})
        response = connection.getresponse()
        data = response.read(LIMIT + 1)
        if response.status != 200 or len(data) > LIMIT:
            raise RuntimeError(f"Relay mailbox rejected the request (HTTP {response.status})")
    envelope = json.loads(data)
    if not envelope["ok"]:
        raise RuntimeError("Relay mailbox rejected the request")
    return envelope["result"]


def deliver(connect, request):
    if not isinstance(request, dict) or request.get("confirmed") is not True:
        raise RuntimeError("Provide one explicitly confirmed operation on protected stdin")
    credentials = {name: request[name] for name in ("vault", "passphrase")}
    scope = request["remote_scope"]
    approved = protection_state(credentials, scope)
    challenge = post(connect, {"operation": "challenge", "actor": approved["device"]})
    signed = citadel("relay-mailbox-sign", **credentials, confirmed=True,
                     remote_scope=scope, trusted_audience=request["trusted_audience"],
                     mailbox_operation=request["mailbox_operation"], argument=request["argument"],
                     challenge=challenge)
    if protection_state(credentials, scope) != approved:
        raise RuntimeError("Citadel protection changed")
    result = post(connect, signed)
    if protection_state(credentials, scope) != approved:
        raise RuntimeError("Citadel protection changed")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("--tls-name", help="certificate DNS name")
    parser.add_argument("--connect-ip", type=ipaddress.IPv4Address, help="explicit TLS destination IPv4")
    parser.add_argument("--ca-file", type=Path, help="PEM trust bundle for the Relay gateway")
    args = parser.parse_args()
    tls_options = (args.tls_name, args.connect_ip, args.ca_file)
    if any(tls_options) and not all(tls_options):
        parser.error("use --tls-name, --connect-ip and --ca-file together")
    minimum_port = 1 if args.tls_name else 1024
    if not minimum_port <= args.port <= 65535:
        parser.error(f"provide a port from {minimum_port} to 65535")
    try:
        data = sys.stdin.buffer.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise RuntimeError("Relay request exceeds the byte limit")
        if args.tls_name:
            name = args.tls_name
            labels = name.split(".")
            if len(name) > 253 or len(labels) < 2 or labels[-1].isdigit() or not all(
                    HOST_LABEL.fullmatch(label) for label in labels):
                parser.error("--tls-name must be a DNS name")
            address = args.connect_ip
            if address.is_unspecified or address.is_multicast or int(address) == 0xffffffff:
                parser.error("--connect-ip must be a concrete unicast IPv4 address")
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.minimum_version = ssl.TLSVersion.TLSv1_3
            context.hostname_checks_common_name = False
            context.load_verify_locations(cafile=str(args.ca_file))

            def connect():
                return RelayTLSConnection(name, args.port, str(address), context)
        else:
            def connect():
                return http.client.HTTPConnection("127.0.0.1", args.port, timeout=5)
        result = deliver(connect, json.loads(data))
    except ssl.SSLCertVerificationError:
        parser.exit(1, "Relay mailbox TLS certificate verification failed\n")
    except RuntimeError as error:
        parser.exit(1, f"Relay mailbox: {error}\n")
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError, http.client.HTTPException):
        parser.exit(1, "Relay mailbox could not process the protected request\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
