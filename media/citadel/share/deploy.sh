#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
test "$(wc -c < ../Citadel.mp4)" -eq 7832136 || { echo "Update the byte count in worker.js for this cut."; exit 1; }
cp ../Citadel.mp4 public/Citadel.mp4
ffmpeg -v error -y -ss 2.6 -i ../Citadel.mp4 -frames:v 1 -q:v 2 public/poster.jpg
npx --yes wrangler@4.177.0 deploy
