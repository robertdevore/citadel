# Installation and packaging

The source installation was verified on Intel macOS 26.6.2 with Kujo 1.10.0, Apple Clang, `pkg-config`, libsodium, libarchive and libcurl. The [README](../README.md) lists required versions. The launcher checks the exact Kujo version before startup. Build and run as your own account. Citadel expects its vault directory to be owned by that account with mode 0700. [Runtime and dependency assessment](release-assessment.md)

## Source installation

From the project directory, run:

```sh
./scripts/build
./citadel doctor
./citadel init
./citadel version
```

For headless use, run the named commands in [the CLI reference](cli.md). For desktop use, run `./citadel start` and open the printed loopback URL in a local browser. Stop the foreground process with Ctrl+C. A launcher that starts Citadel from Finder would need to preserve the same loopback authority, per-launch credentials, protected inputs and clean shutdown.

## Staged offline installation

On the staging machine, create a source archive of the selected commit and record its checksum. On the destination, compare against an independently trusted checksum before extraction. Stage the pinned runtime, compiler, development headers and native libraries for the target machine separately. Keep required assets and synthetic demo data local.

```sh
set -o pipefail
revision=$(git rev-parse HEAD)
git archive --format=tar --prefix=citadel/ "$revision" | gzip -n > "citadel-$revision.tar.gz"
shasum -a 256 "citadel-$revision.tar.gz"
```

On the destination, extract the archive into a private working directory and follow the source installation commands. Use `./citadel offline on` to disable Citadel's model and research connections. Use a dedicated empty directory for the two-vault demo. Two archives of the same commit compared byte for byte on the Intel verification host. The unpacked checkout built using its preinstalled dependencies, initialized a private root, entered offline mode, and populated and listed both synthetic vaults. This exercise used application offline mode on the same host. Physical network isolation and installation on a clean disconnected machine remain verification gates. [Source installation receipt](../artifacts/source-install-verification.json)

## Upgrade and removal

Verify an encrypted backup and keep its credentials and an independently stored ledger checkpoint before updating. Install the candidate in a separate directory and restore the backup into a separate private root for rehearsal. New vaults use format v2. The current build reads v1 and upgrades storage on the first storage-key rotation. Retain the verified backup and prior runtime for rehearsing rollback. [Backup and upgrade procedures](operations.md), [vault format](vault-format.md)

Stop the listener and remove the source installation after preserving backups. Confirm the location of the data root first, especially if you placed `CITADEL_HOME` under the installation directory. Keep the vault directory private and separately owned by the operator.

## Desktop distribution strategy

Use a macOS application bundle for a packaged desktop candidate. Tauri supports bundling per-target sidecars and producing a macOS application bundle. The Kujo runtime and native adapter could remain sidecars, with the desktop layer restricted to startup, trusted loopback navigation and shutdown. Verify packaged library resolution, low-privilege worker behavior, absence of general shell capabilities, credential handling and close-time lock before selecting the packaging approach. Signing and notarization require separate release evidence. [Tauri sidecars](https://v2.tauri.app/develop/sidecar/), [macOS application bundles](https://v2.tauri.app/distribute/macos-application-bundle/)

Kennel handles Kujo project dependencies with a manifest and lockfile. Citadel currently has no separately installed Kujo project dependencies. Native adapter compilation and deployment require a platform-specific build and dependency inventory. If a future Citadel component is published through Kennel, validate its exact package digest and source policy in the release build. [Kujo package workflows](https://docs.kujolang.ai/learn/packages/)
