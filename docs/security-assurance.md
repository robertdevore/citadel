# Security assurance

Citadel is a synthetic-data development milestone on Intel macOS. Development builds have verified packaging and staging evidence. Independent review and production release remain open. [Release assessment](release-assessment.md)

| Implemented property | Verified method and boundary | Residual risk or unverified assumption |
|---|---|---|
| Encrypted catalog and authenticated originals | Native verification exercises Ed25519 known answers, changed ciphertext, wrong key or context, key rotation, and backup restore. | Independent format, nonce and key lifecycle review remains required. A valid old vault copy can remain usable. An independent ledger checkpoint is needed to detect whole-vault rollback. |
| Compartment scope, classification and approvals | CLI, API, workstation and worker fixtures exercise wrong scope, stale and tampered approvals, and policy changes. | Same-account access to an unlocked session is trusted. Cross-platform isolation is unverified. |
| Local handling and reduced plaintext persistence | Synthetic canaries examine persisted vault and backup files and text evidence. The workstation clears protected views on lock. | OS caches, process memory, crash capture, plaintext exports and copies outside Citadel require separate review and operator controls. |
| Desktop protection on system events | The packaged Intel fixture dispatches synthetic sleep, session deactivation, and screen-lock events and verifies the two preferences, WebKit teardown and listener port closure. [Desktop lock evidence](../artifacts/desktop-system-lock-verification.json) | The scope is the app's own listener. Physical event delivery and additional platform coverage remain open. |
| Supervised provider and research access | Loopback and transport fixtures exercise exact approval, bounded concurrency, revocation, and offline cancellation. Model responses must resolve to approved excerpts. | Both approved model tags failed the live semantic relevance gate. One selected an irrelevant instruction-bearing memo for an answerable question, and the other cited it when abstention was expected. |
| Recovery and durability | Fresh-root restores, checkpoint validation, interrupted staging, and a disposable disk-pressure run exercised recovery. Killing lockdown at the publication boundary on APFS and HFS+ verified when active listener access and export approvals are revoked, and that offline mode survives. [Crash verification](../artifacts/publication-crash-verification.json) | Power loss, kernel recovery, and additional filesystem coverage remain open. |
| Bounded Office parsing | The macOS fixture verifies post-sandbox denial of new file and loopback access, input limits, and archive validation. The Intel development bundle passed packaged Office processing. | The tested pure-computation profile is deprecated. Independent confinement and additional platform coverage remain open. |
| Native dependencies and notices | The Intel build verifies pinned source archive checksums before extraction. The packager checks relocated library versions and binds supplied notice files to exact source binary hashes. The checkout OCR fixture traces the libraries actually loaded. [Dependency evidence](../artifacts/native-dependency-upgrade-verification.json), [notice evidence](../artifacts/dependency-notices-verification.json), [OCR loader evidence](../artifacts/checkout-ocr-dependency-verification.json) | Independent review of static dependencies, signing, notarization, and redistribution remains open. |

Production signoff requires independent cryptography, application security, storage and recovery, and model quality reviews. Record the exact supported target and verification evidence before updating maturity. [Formal gates](release-gates.md), [threat model](threat-model.md), [privacy audit](privacy-audit.md), [intelligence evaluation](intelligence-evaluation.md)

## Reproduce the Intel Kujo dependency inventory

Use the source tag for the packaged Kujo executable and a local checkout of the RustSec database. Record the executable SHA-256, source commit, lockfile SHA-256, and advisory database commit. From the Kujo source directory, use the release's default features and the build target declared in the verification receipt. [Kujo release](https://github.com/kujolang/kujo/releases/tag/v1.10.0), [RustSec database](https://github.com/RustSec/advisory-db), [Intel audit receipt](../artifacts/kujo-runtime-dependency-verification.json)

```sh
target=x86_64-apple-darwin
cargo tree --offline --locked --target "$target" --edges normal,build --prefix none --format '{p}'
cargo tree --offline --locked --target "$target" --edges normal,no-proc-macro --prefix none --format '{p}'
cargo metadata --offline --locked --format-version 1 --filter-platform "$target"
cargo audit --no-fetch --db /absolute/path/to/advisory-db \
  --target-arch x86_64 --target-os macos --file Cargo.lock --json
```

Join the two trees to metadata by package name and version. Use the normal tree for the runtime dependency scope. Use the combined tree to identify additional build and procedural-macro inputs. Record which audit matches appear in the target's normal tree. Treat declared licenses as source inventory for the independent redistribution review. [Measured inventory](../artifacts/kujo-runtime-dependencies-intel.csv)

### Intel alpha 2 runtime inventory

The alpha 2 Intel DMGs use the patched runtime in the [build receipt](../artifacts/kujo-runtime-dependency-verification.json), built from Kujo `a801346ed30da6273009c9073ba3726582909fda`. Repeating the target tree and metadata comparison against the [published runtime inventory](../artifacts/kujo-runtime-dependencies-intel.csv) produced 422 normal dependencies and 64 additional build or procedural macro inputs. Two inventory rows changed. Both retain the declared license expression `MIT OR Apache-2.0`.

| Normal dependency | Published 1.10.0 | Patched Intel build |
| --- | --- | --- |
| form_urlencoded | 1.2.2 | 1.2.3 |
| url | 2.5.8 | 2.5.9 |

The initial notice kits included the published lockfile. Both corrected images require the patched lockfile with SHA-256 `067ef7cd0ffbb1dd48544301e67759606ce1d65f55354f86178ae80fc52d74bb` and the matching license and notices from the same commit. This inventory records source declarations. Independent review of redistribution terms and current dependency status remains open.
