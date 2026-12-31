# Release acceptance gates

**December 31, 2026.** [Citadel 0.1.0](release-0.1.0.md) is an unsigned Intel evaluation release. Live Analyst is excluded. Earlier receipts describe their respective development builds. Production assurance and platform qualification remain separate from this release.

## 0.1.0-alpha.2 private Intel preview, December 30, 2026

Use the [alpha 2 guide](alpha-2.md) and [verified image hashes and test results](../artifacts/alpha-2-intel.json). Retire alpha 1 and earlier test images. The corrected images from `48955ba` bundle the lockfile for the patched runtime. Both images passed copied-app tests, including automatic locks and listener shutdown.

All 100 deterministic cases passed across 15 complete suites. Eleven suites used `533880b` with identical application and suite sources. Desktop, OCR, offline installation and intelligence used `48955ba`. The receipt retains earlier attempts, including timeouts. The final 62-case intelligence run passed with the slow-provider fixture port free. The separate crash matrix passed 22 cases. Repeat all suites against a single final signed candidate.

Both [live models](intelligence-evaluation.md) failed relevance and abstention checks. Keep live Analyst off. Exclude it from the public build or qualify it before release. Apple Silicon compilation covers adapter objects and the launcher only. Clean disconnected installation, upgrade and recovery, assistive technology testing, independent reviews, signing and notarization remain open.

## 0.1.0-alpha.1 private Intel preview, December 28, 2026

The [alpha verification receipt](../artifacts/alpha-1-intel.json) records 99 distinct passing cases across 15 release-stage Eval suites including targeted reruns. Initial attempts include timeouts and failed assertions. This is cumulative evidence. The 61-case intelligence suite passed 56 initially and five on individual reruns. The OCR package case passed on a filtered retry with the original 100-second limit. The separate extracted OCR run also exercised sleep, session and screen-lock handling.

The CLI and workstation source for these runs match the alpha packages. The first runs preceded the desktop startup fix. WebKit took 10.9 seconds to load during a diagnostic run, exceeding the old eight-second limit. Both ZIPs use the 20-second window from `ca286cd`. The embedded preview test matched that window in `16b390a`. The standard and OCR packages verified 94 and 117 files after extraction. The network-denied build and prior-vault restore used the same Intel host.

Use the [tester guide](alpha-1.md) with synthetic data only. Live model quality remains open. The local pass does not qualify a clean physical offline machine, Apple Silicon, signing, notarization or independent review. The production requirements below still apply.

## Acceptance criteria

The current Intel macOS build is a synthetic-data development milestone. Use the table to assess a specific candidate commit. A development pass is evidence for the tested configuration. Release approval requires a passing result for every applicable gate, including the independent reviews.

Record the candidate commit, host and runtime versions, command, evidence digest or reviewer receipt, and result for each gate. Treat a skipped check, unsupported target, missing receipt, or unresolved release-blocking finding as open. Preserve failures alongside later retests.

The patched Intel runtime passed all 61 deterministic release cases on candidate `89e154e`. The two approved local-model runs used the same source candidate and the nine annotated datasets. The 1.5B and 3B models matched 29 and 39 of 56 expected evidence sets, respectively. Each abstained correctly on 7 of 17 questions requiring model abstention. The live quality gate remains open. [Release and model receipts](../artifacts/intelligence-quality-verification.json)

Citadel's Eval suites set command-policy validation explicitly in each custom release overlay. Use `policy-explain --policy-stage release` to check the effective command and path policies. The policy audit covers all 15 suites. Behavioral reruns covered reporting, image previews, batch intake, email, source citations, offline installation, media, and redaction. [Eval policy verification](../artifacts/release-eval-policy-verification.json)

All 12 cases across structured data, XML and YAML, saved web pages, ZIP intake, optional OCR, and desktop packaging passed on Intel macOS across the initial runs and targeted rechecks. The receipt preserves the initial failures and timeout. The Chromium rechecks selected only the browser cases, and the standard desktop recheck used a fresh bundle from the same build. [Eval policy verification](../artifacts/release-eval-policy-verification.json)

| Gate | Accept a candidate when | Current development evidence | Independent review |
|---|---|---|---|
| Cryptographic integration | Native known-answer vectors and rejection tests pass on every supported platform. A reviewer verifies binding, nonce and randomness use, and the authenticated formats. | [Native crypto fixture](../scripts/verify-native-crypto), [vault format](vault-format.md) | Cryptography specialist |
| Key management | Rewrap, recovery, epoch changes, key retirement, rollback anchors, and recipient trust pass on supported platforms. Review backup key lifetimes and revocation limits. | [Rotation evidence](../artifacts/rotation-verification.json), [legacy format fixture](../scripts/verify-legacy-format) | Cryptography and key custody specialist |
| Compartment isolation | Denial cases pass at storage, retrieval, exports, reports, model context, browser, API, and background worker boundaries across supported platforms. | [CLI fixtures](../tests/integration.py), [API evidence](../artifacts/local-api-verification.json) | Application security reviewer |
| Plaintext leakage | Synthetic canaries remain absent from persistence, logs, exports outside approval, diagnostics, browser caches, and crash artifacts. Review memory and OS-owned exposure on each supported platform. | [Privacy audit](privacy-audit.md), [verification receipt](../artifacts/security-privacy-verification.json) | Application security reviewer |
| Firewall enforcement | Observed model and research traffic matches the reviewed payload and destination. Offline, lockdown, timeouts, and configuration changes invalidate pending or running work as specified. | [Worker evidence](../artifacts/worker-observability-verification.json), [research evidence](../artifacts/research-verification.json) | Application and network security reviewer |
| Authorization integrity | Tampered, replayed, expired, revoked, stale, and cross-scope authorization fails across interfaces. A reviewer checks authorization coverage at all sensitive entry points. | [Terminal evidence](../artifacts/terminal-verification.json), [session evidence](../artifacts/session-protection-verification.json), [reporting Eval suite](../evals/reporting.json) | Application security reviewer |
| Dependency review | The candidate inventories and hashes native dependencies, identifies licenses and advisories, and documents accepted residual risks for each supported target. | [Dependency inventory tool](../scripts/verify-dependencies), [Intel native dependency verification](../artifacts/native-dependency-upgrade-verification.json), [bundled notices](../artifacts/dependency-notices-verification.json), [Kujo runtime audit](../artifacts/kujo-runtime-dependency-verification.json) | Release reviewer |
| Backup restoration | A tested backup can be restored into a fresh private root and inspected without replacing live data. Integrity, interrupted transfers, rollback, and recovery credentials pass on recommended filesystems. | [Recovery evidence](../artifacts/recovery-verification.json) | Operations reviewer |
| Crash recovery | Interruptions at durable write and commit boundaries preserve the last verified state or converge on verified recoverable state. Exercise disk pressure and supported filesystem behavior. | [Publication and lockdown crash evidence](../artifacts/publication-crash-verification.json), [disk-pressure fixture](../scripts/verify-disk-pressure.py), [integration fixtures](../tests/integration.py) | Storage and reliability reviewer |
| Prompt injection and citations | The worker rejects invented or altered citations and action-shaped responses. Approved local models satisfy a separate relevance and abstention benchmark on representative adversarial and ordinary sources. | [Deterministic security fixture](../tests/analyst_security_test.kujo), [annotated quality fixture](../tests/intelligence_quality.py) | Model evaluation reviewer |
| Threat model | Reviewers reconcile the deployed architecture and documented assumptions, then resolve findings or explicitly record accepted residual risks. | [Threat model](threat-model.md) | Independent security reviewer |
| Documentation | A fresh operator completes setup, backup and restore, offline operation, upgrade, and incident-reporting workflows on each supported target. Release notes match the tested feature set. | [Operator instructions](operations.md), [security reporting](../SECURITY.md), [release assessment](release-assessment.md) | Operator and release reviewer |
| Reproducible offline installation | Rehearse from authenticated staging inputs on each supported target. Verify a fresh install, bundled dependencies, and prior-vault restore with networking unavailable. | [Intel offline install receipt](../artifacts/offline-install-verification.json), [reproduction instructions](installation.md#intel-offline-installation-and-restore-rehearsal) | Operator and release reviewer |

Keep Intel macOS results scoped to that platform. Apple Silicon and any further targets need their own runtime, packaging, isolation, and filesystem evidence. Signing, notarization, and independent audit require their own receipts before a release may claim them.

The published Kujo 1.10.0 runtime uses `url` 2.5.8, which RustSec flags for denial of service. Static inspection found zero Citadel calls to the affected Kujo builtin. Application reachability remains unverified. The December 2 RustSec snapshot flagged the published lockfile for both macOS targets and reported zero matches for the patched source lockfile using `url` 2.5.9. The digest-pinned Intel build from that patched source passed the offline release Eval and a separate packaged v1-to-v2 migration. All 59 deterministic intelligence cases passed with the patched runtime on candidate `00b2f62`. Live model qualification, Apple Silicon execution, and independent review remain open. [RustSec advisory](https://rustsec.org/advisories/RUSTSEC-2026-0592.html), [target-filtered audit and patched build receipts](../artifacts/kujo-runtime-dependency-verification.json)

## Checking a complete set of Eval results

Run each suite with the release policy in a fresh output tree for one candidate. Use one directory per filename without the extension, for example `.state/candidate/intelligence` for `evals/intelligence.json`. Retain earlier failures in a separate tree when repeating a suite. Run Eval's `verify-manifest` for each output directory, then check coverage from the repository root.

```sh
kujo run --isolated-imports --allow-fs-read scripts/check-release-evals.kujo .state/candidate
python3 tests/release_evals.py
```

The reader verifies each saved result against its receipt and the current suite definition. It returns exit 1 for incomplete coverage, a filtered run with skipped cases, a failed case, a different policy stage or mismatched evidence. A pass covers only the saved Eval suites. Separate records must establish which commit and build were run, authenticate the evidence and record external reviews. Keep cumulative retry evidence labeled separately.
