#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
contents="$PWD/Citadel.app/Contents"
export PATH="$contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin"
demo=$(mktemp -d "$HOME/Citadel-Alpha.XXXXXXXX")
export CITADEL_HOME="$demo/vaults"
mkdir "$demo/backup"
printf 'Synthetic test directory: %s\n' "$demo"
cli="$contents/Resources/workstation/citadel"
"$cli" --json demo --backup-to "$demo/backup" > "$demo/receipt.json"
"$cli" offline on
printf 'Unlock Meridian calibration · synthetic with this demo passphrase:\n'
/usr/bin/plutil -extract result.demo_passphrase raw -o - "$demo/receipt.json"
printf '\nLeave this window open while testing. Quit Citadel when finished.\n'
exec "$contents/MacOS/Citadel"
