# Installation and packaging

The source installation was verified on Intel macOS 26.6.2 with Kujo 1.10.0, Apple Clang, `pkg-config`, libsodium, libarchive and libcurl. The macOS SDK selected by `xcrun` supplies libxml2 and Expat headers. YAML processing uses libyaml 0.2.5 or later through the `yaml-0.1` pkg-config module. The development bundle includes a relocated libyaml. The [README](../README.md) lists required versions. The launcher checks the exact Kujo version before startup. Build and run as your own account. Citadel expects its vault directory to be owned by that account with mode 0700. [Runtime and dependency assessment](release-assessment.md)

## Source installation

From the project directory, run:

```sh
./scripts/build
./citadel doctor
./citadel init
./citadel version
```

For headless use, run the named commands in [the CLI reference](cli.md). For browser use, run `./citadel start` and open the printed loopback URL in a local browser. Enter the separate access code in the connection form. Stop the foreground process with Ctrl+C.

### Stage native dependencies

Use this procedure to build the reviewed dependency versions under your own account. It leaves system package installations untouched. Install CMake, a C compiler, `make`, `pkg-config`, and the libcurl and libyaml development inputs before going offline.

Download the following release archives to one directory. Keep their original filenames.

- XZ 5.8.4, `xz-5.8.4.tar.gz`. [Upstream release](https://tukaani.org/xz/), [Homebrew checksum record](https://formulae.brew.sh/api/formula/xz.json)
- libsodium 1.0.22, `libsodium-1.0.22.tar.gz`. [Upstream release](https://github.com/jedisct1/libsodium/releases/tag/1.0.22-RELEASE), [Homebrew checksum record](https://formulae.brew.sh/api/formula/libsodium.json)
- libarchive 3.8.11, `libarchive-3.8.11.tar.xz`. [Upstream release](https://github.com/libarchive/libarchive/releases/tag/v3.8.11), [Homebrew checksum record](https://formulae.brew.sh/api/formula/libarchive.json)

Pass a new prefix inside an existing private directory. Keep the prefix at that location so the source build can find its libraries. The staging script verifies SHA-256 before extraction and checks that libarchive links the staged liblzma. The desktop packager relocates the selected dylibs into the app.

```sh
./scripts/stage-macos-dependencies /absolute/path/to/archives /absolute/path/to/native-prefix
export PKG_CONFIG_PATH="/absolute/path/to/native-prefix/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
./scripts/build
./scripts/verify-dependencies --inventory
```

An existing build or app bundle keeps its original dependencies until rebuilt. Citadel applies and verifies local ad hoc signatures on arm64 binaries after rewriting their library paths. Developer ID distribution signing and notarization remain separate release gates. The packager checks the copied libarchive, libsodium, and any bundled liblzma against their minimum versions, then records the observed versions in the bundle manifest. XZ 5.8.4 fixes an issue in earlier releases. [Apple Silicon signing requirements](https://developer.apple.com/documentation/macos-release-notes/macos-big-sur-11_0_1-universal-apps-release-notes), [XZ advisory](https://github.com/tukaani-project/xz/security/advisories/GHSA-5qpq-xqfv-j9pg)

## Staged offline installation

On the staging machine, create a source archive of the selected commit and record its checksum. On the destination, compare against an independently trusted checksum before extraction. Stage the pinned runtime, compiler, development headers and native libraries for the target machine separately. Keep required assets and synthetic demo data local.

```sh
set -o pipefail
revision=$(git rev-parse HEAD)
git archive --format=tar --prefix=citadel/ "$revision" | gzip -n > "citadel-$revision.tar.gz"
shasum -a 256 "citadel-$revision.tar.gz"
```

On the destination, extract the archive into a private working directory and follow the source installation commands. Use `./citadel offline on` to disable Citadel's model and research connections. Use a dedicated empty directory for the two-vault demo. The source fixture populated and listed both synthetic vaults. [Source installation receipt](../artifacts/source-install-verification.json)

### Intel offline installation and restore rehearsal

Run the following from a Git checkout that contains the earlier baseline. Put Kujo 1.10.0 and `pkg-config` on `PATH`, stage the native build prerequisites above, and use a writable temporary directory.

```sh
python3 tests/offline_install.py --candidate HEAD --previous 7f48604ba2a38dc8ee29b82e5b038b46495c04ca \
  --native-prefix /absolute/path/to/native-prefix
```

The previous build uses the host's installed development libraries. Pass `--previous-native-prefix` when rehearsing an upgrade from a previous installation built with a separate staged prefix.

For the release-stage Eval, set `CITADEL_OFFLINE_NATIVE_PREFIX` to the staged candidate prefix before running `evals/offline-install.json`. Set `CITADEL_OFFLINE_PREVIOUS_NATIVE_PREFIX` to use a separate prior-build prefix and `CITADEL_OFFLINE_NOTICES` to embed a matching notice manifest. Set `CITADEL_OFFLINE_RUNTIME_SHA256` to the trusted digest from the runtime build or release evidence. The fixture copies the Kujo executable from `PATH` to a private staging directory, verifies it before execution, and checks the installed copy against the same digest. The equivalent command-line options take precedence when invoking the fixture directly.

The fixture compares repeated archives, verifies their tracked file lists, builds both commits with process networking denied, and installs a copy of the candidate bundle under a fresh synthetic home. It tests the installed CLI with Homebrew roots, the source checkouts, and the staging runtime denied. It verifies a prior-version backup restore through the bundled runtime, confirms the original digest and search result, checks the activity ledger, and tests refusal to overwrite the restored vault. [Offline installation receipt](../artifacts/offline-install-verification.json), [Release-stage Eval](../evals/offline-install.json)

The `df57f59` Intel candidate passed the release-stage rehearsal with staged dependencies and eight bundled notice components. The installed CLI restored and verified the prior vault's original, index search, and activity ledger under process network denial. [Current rehearsal receipt](../artifacts/release-eval-policy-verification.json)

The Intel rehearsal also launches the reinstalled desktop app with a localhost exception to the fixture's network restrictions. A process under that profile was denied a UDP connection to a reserved test address without sending data. The installed WebView authenticated to its isolated listener, then closed it and discarded its session. The restored vault files remained byte-identical. A physically disconnected clean host, Apple Silicon, signing, and notarization remain open. [Offline installation evidence](../artifacts/offline-install-verification.json)

## Upgrade and removal

Verify an encrypted backup and keep its credentials and an independently stored ledger checkpoint before updating. Install the candidate in a separate directory and restore the backup into a separate private root for rehearsal. New vaults use format v2. The current build reads v1 and upgrades storage on the first storage-key rotation. Retain the verified backup and prior runtime for rehearsing rollback. [Backup and upgrade procedures](operations.md), [vault format](vault-format.md)

To remove the desktop installation, quit Citadel and move `Citadel.app` from its installation folder to the Trash. Keep the data root, verified backups, and recovery material if you may reinstall. The default data root is `~/.citadel`. If you set `CITADEL_HOME`, confirm that path before removing either a desktop or source installation. To remove the source installation, stop its listener before removing the checkout. For a reinstall, verify the new bundle and use the same private data root.

Integrated candidate `66eac39` reproduced its Git archive, rejected a changed bundle file, and restored an encrypted backup from `e58c326` through the bundled CLI under process network denial. The same Intel host verified the original, index search and activity ledger. The unsigned desktop smoke verified all 78 package files and simulated the three lock events. Physical offline installation, signing and notarization remain open. [Offline receipt](../artifacts/offline-install-verification.json), [desktop receipt](../artifacts/desktop-package-verification.json)

### Rehearse a v1 vault upgrade

Use the legacy baseline below to build a v1 vault and an unmanifested encrypted backup. The fixture restores it into a separate private home with the packaged CLI, then rotates the restored vault's root key and passphrase to migrate it to v2.

```sh
python3 tests/offline_install.py --candidate HEAD --previous 2cf9a419e48dbe24546081540a5512ff3f3a58fe \
  --legacy-v1 --native-prefix /absolute/path/to/native-prefix \
  --previous-native-prefix /absolute/path/to/native-prefix
```

The Intel rehearsal verified the original digest, full-text search, the previous ledger checkpoint, and the Courier identity after rotation. The rotated copy rejected its old passphrase. The earlier vault and backup remained usable. The fixture denies process networking and access to supplied build inputs when using the installed CLI. [Offline upgrade receipt](../artifacts/offline-install-verification.json)

## Optional local OCR

Build the regular host first. With Tesseract 5.5 or later, Leptonica, and a trusted English `eng.traineddata` file already installed, build the optional worker. The builder reads the local model and embeds it in the worker. It never fetches a model from a catalog or a URL.

```sh
./scripts/build
./scripts/build-ocr /absolute/path/to/eng.traineddata
```

Build the worker with the same staged libsodium prefix as the regular host. The builder stages a private dependency directory and checks its library versions before switching the checkout to the new worker. It retains previous directories so already launched workers can finish. Rebuild after updating native dependencies. To include the worker in a local development app, use `python3 scripts/package-macos.py --with-ocr --output .build/Citadel-OCR.app`. The checkout builder and the packager both check the interfaces before reusing the host's libarchive and liblzma for OCR dependencies. The package records the SHA-256 of the model bytes embedded in its worker. A standard package omits the OCR worker. To verify the OCR variant, use `python3 tests/desktop_package.py .build/Citadel-OCR.app --expect-ocr`.

## Intel macOS desktop development bundle

The desktop packager copies workstation source paths from the checked-in inventory. Keep it in sync with new runtime modules or browser assets. The bundle's manifest records the inventory digest alongside the packaged file digests. [Workstation inventory](../scripts/workstation-files.txt)

Build the native adapter and the local application bundle with the pinned Kujo runtime installed. Use a fresh output path when rebuilding. The package script publishes the complete bundle without overwriting a prior build.

```sh
./scripts/build
python3 scripts/package-macos.py
python3 tests/desktop_package.py .build/Citadel.app
open .build/Citadel.app
```

To require the exact approved runtime bytes, pass `--runtime /absolute/path/to/kujo --runtime-sha256 SHA256` to the packager. Use the executable digest from verified release or build evidence. The packager checks the staged copy before running it. Pass the same digest as `--expect-runtime-sha256 SHA256` to the desktop verifier or as `--runtime-sha256 SHA256` to the offline rehearsal. [Kujo release](https://github.com/kujolang/kujo/releases/tag/v1.10.0), [Intel runtime verification](../artifacts/kujo-runtime-dependency-verification.json)

The Intel fixture rejected an unmatched runtime before invoking it, verified the digest again in the installed bundle, and restored and rotated a legacy v1 backup with process networking denied. The desktop smoke checked all 78 files and the three simulated lock events. [Pinned runtime verification](../artifacts/desktop-package-verification.json)

The bundle contains Kujo 1.10.0, Citadel's native adapter and relocated non-system libraries, the workstation, and a file checksum manifest. The AppKit wrapper uses a nonpersistent WebKit data store and opens a per-launch loopback listener. Before loading the workstation, it verifies the listener's one-time startup proof through a credential-free request. WebKit checks the exact origin and proof on navigation. Closing the window or choosing Quit stops the supervised listener and discards the browser session. The native host also watches the desktop process so its listener closes after an abrupt parent exit. Display preferences in that session are temporary. The wrapper uses the same private vault location as the CLI. [Desktop verification receipt](../artifacts/desktop-package-verification.json), [Apple WebKit data stores](https://developer.apple.com/documentation/webkit/wkwebsitedatastore/nonpersistent())

On the staging host, record the SHA-256 of `Citadel.app/Contents/Resources/manifest.json`. Supply that digest through a trusted channel, along with this verifier from a trusted source checkout. Verify the copied development bundle before launching it. The verifier checks the trusted manifest and the actual file inventory without executing anything in the bundle. Current manifests bind file contents and permission bits. Earlier manifests verify the file contents.

```sh
python3 scripts/verify-macos-package.py /absolute/path/to/Citadel.app \
  --manifest-sha256 "$trusted_manifest_sha256"
```

The desktop app also closes when it receives a macOS sleep, session deactivation, or screen-lock notification. It releases the WebKit session and stops its listener. Open Citadel again and enter the vault passphrase to resume. These settings apply to the desktop app's own listener. Foreground CLI listeners use their configured inactivity and visibility policies. [Apple sleep notification](https://developer.apple.com/documentation/appkit/nsworkspace/willsleepnotification), [Apple session notification](https://developer.apple.com/documentation/appkit/nsworkspace/sessiondidresignactivenotification)

The Intel development bundle from `dd7830c` includes the citation review prompt. Verification matched all 90 packaged file digests and eight notice components, and exercised WebKit startup, normal close, and simulated sleep, session deactivation, and screen lock. The listener closed and the protected view was discarded in each case. [Desktop verification receipt](../artifacts/desktop-package-verification.json)

The full bundle smoke also exercised the packaged CLI, document and media intake, redaction, semantic retrieval, and PDF report export. After abrupt parent exit, the listener stopped and the packaged CLI verified the synthetic vault. [Full bundle smoke receipt](../artifacts/desktop-package-verification.json)

A later Intel bundle also verified the full approved Analyst excerpt on PDF page two and an authenticated encrypted backup seeded by the packaged demo. The archive was extracted again and all 90 file digests matched its manifest. The smoke run verified all eight notice components and simulated sleep, session deactivation, and screen lock. [Current Intel bundle receipt](../artifacts/desktop-package-verification.json)

The source inventory check verified 67 packaged workstation files from both a checkout and an extracted Git archive. The checkout check excluded an unlisted file and symlink and rejected a listed file replaced by a symlink. The resulting unsigned Intel bundle passed the desktop smoke with all 78 file digests verified. [Source inventory receipt](../artifacts/desktop-package-verification.json)

Both desktop settings default to enabled. Open **Citadel → Session Protection** to toggle **Lock on Sleep** or **Lock on Screen Lock or Session Switch**. The check marks show the active settings. Changes apply immediately and persist across launches. For a scripted installation, use the corresponding command and restart the app. Use `YES` to enable it again.

```sh
defaults write ai.kujolang.citadel LockOnSleep -bool NO
defaults write ai.kujolang.citadel LockOnSessionLock -bool NO
```

Run `python3 tests/desktop_package.py .build/Citadel.app --expect-lock-events` to exercise the handlers with synthetic dispatch.

The bundle includes the optional Relay mailbox client at `Contents/Resources/workstation/scripts/relay-mailbox-client.py` and the gateway configuration at `Contents/Resources/workstation/deploy/relay.Caddyfile`. The client uses Python 3 and the adjacent workstation installation. Operators start the mailbox separately and provide Caddy only when they want a TLS gateway. [Relay transport](synchronization.md#optional-tls-gateway)

### Embed third-party notices

Collect the notices from the exact Kujo release and native library inputs used for the package. Put the files in a directory per component beside a JSON manifest. Name the runtime directory `kujo` and each library directory after its bundled filename, such as `libarchive.13.dylib`. Record the SHA-256 of each source binary before relocation. For the standard Intel build, `./scripts/verify-dependencies --inventory` provides those hashes. Match Kujo's executable hash to the release checksums and collect its license and third-party notices from the release source. [Kujo 1.10.0 release](https://github.com/kujolang/kujo/releases/tag/v1.10.0)

This example shows one entry. Include an entry for Kujo and for every library the package copies.

```json
{
  "schema": "citadel-third-party-notices/v1",
  "components": {
    "kujo": {
      "sha256": "3cab11522ed34d22be09d33ac16d5c4af9887ec0e70f8c4ef93818864d514c14",
      "source": "https://github.com/kujolang/kujo/releases/tag/v1.10.0",
      "files": ["LICENSE", "THIRD_PARTY_NOTICES.md"]
    }
  }
}
```

```sh
python3 scripts/package-macos.py --notices /absolute/path/to/notices.json --output .build/Citadel-Reviewed.app
python3 tests/desktop_package.py .build/Citadel-Reviewed.app --expect-notices
```

The packager validates coverage and binary hashes before publication, copies the supplied text to `Contents/Resources/Notices`, and includes the resulting files in the package checksum manifest. With `--with-ocr`, include an `eng.traineddata` entry and its source notices in addition to the entries for the OCR libraries. The `source_dependency_sha256` map in a development bundle's manifest lists the exact input hashes for either variant. To rehearse standard offline installation with a notice kit, pass the same `--notices` option to `tests/offline_install.py`. Review the upstream notice contents, any additional obligations for static components, and the redistribution terms separately.

Optional semantic search uses the host's installed English Natural Language sentence model revision 1. The development bundle links the operating system framework. The model is loaded when indexing or searching an existing semantic index. If that model is unavailable, use the lexical search modes. [Semantic search operation](operations.md#optional-semantic-and-hybrid-search)

Packaging uses macOS copy-on-write cloning for the bundled Kujo executable where the filesystem supports it. The copy falls back to ordinary file copying across incompatible volumes. The packaged manifest still verifies the runtime's exact bytes.

Use the packaged CLI from a terminal with the bundle's runtime on `PATH`.

```sh
contents="$PWD/.build/Citadel.app/Contents"
PATH="$contents/Resources/bin:/usr/bin:/bin" "$contents/Resources/workstation/citadel" doctor
```

The development bundle uses AppKit and WebKit, which are provided by macOS. Tauri remains a distribution option for further supported platforms. Independent review, Apple Silicon and clean-host execution, signing, and notarization remain open. [Tauri sidecars](https://v2.tauri.app/develop/sidecar/), [macOS application bundles](https://v2.tauri.app/distribute/macos-application-bundle/)

Kennel handles Kujo project dependencies with a manifest and lockfile. Citadel currently has no separately installed Kujo project dependencies. Native adapter compilation and deployment require a platform-specific build and dependency inventory. If a future Citadel component is published through Kennel, validate its exact package digest and source policy in the release build. [Kujo package workflows](https://docs.kujolang.ai/learn/packages/)

## Private alpha 2 disk images

Build the Intel app with a trusted runtime digest and matching notices as described above. Check the manifest digest from the trusted staging run before building a disk image. Use a separate output directory for each build. The packager validates the alpha version, patched runtime, permissions, dependency notices and file hashes, then mounts the compressed image read-only and repeats the checks before publishing it without replacement.

```sh
mkdir -p .build/0.1.0-alpha.2
python3 tests/preview_package.py .build/Citadel.app
python3 scripts/package-preview.py .build/Citadel.app \
  --manifest-sha256 "$TRUSTED_MANIFEST_SHA256" --output-dir .build/0.1.0-alpha.2
```

Repeat with the OCR app and its own manifest digest. The [private tester guide](alpha-2.md) is included. These images are unsigned. Only share them within the authorized test group. They require separate production signing, notarization and verification on a clean disconnected machine.

### Patched runtime notice check

The Intel runtime with SHA-256 beginning `2ec51904` uses Kujo commit `a801346ed30da6273009c9073ba3726582909fda`. Stage `Cargo.lock`, `LICENSE` and `THIRD_PARTY_NOTICES.md` from that exact commit. The original published 1.10.0 lockfile records url 2.5.8 while this executable uses 2.5.9. The app packager checks all three source file digests when embedding these notices. The disk image packager checks them again. Prior alpha 1 notice kits need their lockfile replaced before reuse. Preserve historical receipts with their original digests.
