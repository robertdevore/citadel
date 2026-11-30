# Release assessment

Current maturity is a development milestone on Intel macOS. Production release gates remain open. No outside security review, code signing, notarization, or platform certification has taken place.

## Verified scope

| Area | Evidence |
|---|---|
| Runtime and dependencies | Kujo 1.10.0 default VM with isolated imports and explicit capabilities. Apple Clang 17 builds the C adapter against libsodium 1.0.20 with compiler warnings treated as errors. |
| Cryptography and isolation | Tests exercise wrong passphrases, tampering, truncation, trailing bytes, object context mismatch, missing originals, passphrase rewrap, one-time recovery, signed checkpoints, recipient exchange, key pinning, and cross-compartment requests. |
| Storage and recovery | Synthetic multi-frame binary import, duplicate receipts, mode-0600 storage, encrypted backup with restoration into a new root, two serialized concurrent imports, and orphan detection. Checkpoint exercise includes complete rollback with and without the external anchor. |
| Policy and egress | Tests bind approvals to the payload, destination, scope, operation, policy version, and expiry. APIs reject a missing bearer, wrong authority or origin, and operations that require local filesystem or provider access. |
| Workstation | Chrome smoke exercises vault creation, compartment creation, text import, search, original verification, and visible lock. Workstation renders imported content as text. |
| Intelligence | Synthetic cases exercise duplicate-source grouping, explicit contradiction, immutable revision history, dated event ordering, scoped retrieval, Overwatch, deterministic dossier generation, and rejection of fabricated citation numbers. |
| Model | The optional live Ollama check covers the local-only endpoint, Public-only payload, selection and abstention forms, and ticket consumption. This is a smoke test with a synthetic fixture, not a model-quality benchmark. |

Run `./scripts/verify` for the deterministic checks. The browser test requires Python Playwright and the installed macOS Chrome binary, and runs with `CITADEL_BROWSER_TEST=1 python3 tests/workstation.py`. The live-model test uses an installed local-only service and runs with `CITADEL_OLLAMA_TEST=1 python3 tests/integration.py CitadelTests.test_model_live_extracts_verified_references_only`. The [Spec](../specs/development-gate.spec.yml) and [Eval suite](../evals/intelligence.json) identify the deterministic development gates.

## Storage-key rotation

Focused CLI checks cover compartment and vault rotation, multi-frame, empty and text originals, stable evidence identifiers, rejection of replayed old object ciphertext, backup compatibility, preserved ledger and Courier trust, credential retirement, aborted staging, and retry after an actual macOS immutable-file unlink failure. A format upgrade probe creates a v1 vault with the prior release commit, rotates it using the current checkout, confirms the v1 program refuses further access, and verifies the historical checkpoint against the upgraded vault. This evidence does not establish secure erasure of filesystem snapshots or backups.

## Measurements

The [benchmark receipt](../artifacts/intel-benchmark.json) records a cold CLI process per operation on macOS 26.6.2, Intel Core i7-9750H, 16 GiB RAM, and an 8 MiB synthetic binary. Startup, unlock, and search use medians of five calls. Import, verify, backup and restore are individual samples. Timings include process launch, Argon2id where applicable, file I/O, and synchronization. Reproduce with `python3 scripts/benchmark.py`. There is no large-corpus, disk-exhaustion, sustained memory/CPU, or long-running stability baseline.

## Unmet production gates

- Independently review format details, key management, API/session boundary, file-export crash residue, backup behavior, dependency integrity, and model egress. Establish automated custody of external checkpoint state or explicitly operationalize manual custody.
- Add platform credential stores, hardware-backed keys, independently governed checkpoint and Courier identity rollover, encrypted device synchronization, and migration tooling for future schemas.
- Verify larger corpora and workload isolation. Add bounded workers, background task cancellation and quota management, corpus-specific semantic retrieval, and scheduled workflows with explicit credential custody.
- Add sandboxed rich parsing and OCR, redaction and a policy-mediated network gateway before enabling any authorized remote transport.
- Expand historical/event uncertainty, source independence, workflow lifecycle, intelligence evaluation quality, editable visual workspaces and accessible browser tests. The current graph has an accessible relationship list and the timeline has chronological rows.
- Test Apple Silicon, Linux, and Windows packages before making compatibility claims. The current workstation is delivered in a local browser. Native installer, Code Signing, Gatekeeper verification and offline distribution bundles remain open.

The implementation keeps these capabilities outside the advertised product surface. The full engineering directive remains open.

## Implementation composition

Measured with tracked-file line counts at the development milestone. Counts include blank lines and comments.

| Surface | Files | Lines |
|---|---:|---:|
| Kujo production core, CLI, API, and synthetic demo | 15 | 1,463 |
| C adapter and header | 3 | 599 |
| Workstation HTML, CSS, and JavaScript | 3 | 507 |
| POSIX launch, build and verification wrappers | 3 | 50 |
| Kujo policy and analyst verification fixture | 1 | 25 |
| Python application/browser tests and benchmark | 3 | 538 |

Kujo owns data models, policy, authorization, storage publication, ledger logic, search, intelligence, backup, CLI and HTTP routing. Native code provides POSIX terminal input and pipe transport, Argon2id, secretstream, signing, sealed boxes, and authenticated export publication. Kujo supplies CSPRNG, HMAC, SHA-256, AES integration, confined filesystem operations, advisory locking and HTTP primitives. The repository adds no reusable upstream packages. Candidate upstream work includes secret-carrying anonymous child stdin, caller-bound stream context, and verification without plaintext publication.
