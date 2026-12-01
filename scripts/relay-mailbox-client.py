#!/usr/bin/env python3
"""Run one explicitly confirmed Relay operation against the loopback mailbox."""
import argparse
import http.client
import json
from contextlib import closing
from pathlib import Path
import subprocess
import sys

LAUNCHER = Path(__file__).resolve().parents[1] / "citadel"
LIMIT = 150000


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


def post(port, payload):
    with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=5)) as connection:
        connection.request("POST", "/relay/v1", json.dumps(payload), {"Content-Type": "application/json"})
        response = connection.getresponse()
        data = response.read(LIMIT + 1)
        if response.status != 200 or len(data) > LIMIT:
            raise RuntimeError(f"Relay mailbox rejected the request (HTTP {response.status})")
    envelope = json.loads(data)
    if not envelope["ok"]:
        raise RuntimeError("Relay mailbox rejected the request")
    return envelope["result"]


def deliver(port, request):
    if not isinstance(request, dict) or request.get("confirmed") is not True:
        raise RuntimeError("Provide one explicitly confirmed operation on protected stdin")
    credentials = {name: request[name] for name in ("vault", "passphrase")}
    scope = request["remote_scope"]
    approved = protection_state(credentials, scope)
    challenge = post(port, {"operation": "challenge", "actor": approved["device"]})
    signed = citadel("relay-mailbox-sign", **credentials, confirmed=True,
                     remote_scope=scope, trusted_audience=request["trusted_audience"],
                     mailbox_operation=request["mailbox_operation"], argument=request["argument"],
                     challenge=challenge)
    if protection_state(credentials, scope) != approved:
        raise RuntimeError("Citadel protection changed")
    result = post(port, signed)
    if protection_state(credentials, scope) != approved:
        raise RuntimeError("Citadel protection changed")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("provide a loopback port from 1024 to 65535")
    try:
        data = sys.stdin.buffer.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise RuntimeError("Relay request exceeds the byte limit")
        result = deliver(args.port, json.loads(data))
    except RuntimeError as error:
        parser.exit(1, f"Relay mailbox: {error}\n")
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError, http.client.HTTPException):
        parser.exit(1, "Relay mailbox could not process the protected request\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
