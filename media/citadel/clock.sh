#!/bin/bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "${BLOODSHOT:?Point BLOODSHOT at a disposable configured checkout}"
cp "$here/citadel.blood" src/examples/flagship/
./scripts/bloodshot build citadel
./target/citadel 2>target/citadel.poses
grep '^pose ' target/citadel.poses | cut -d' ' -f2- > "$here/poses.txt"
test "$(wc -l < "$here/poses.txt")" -eq 648
