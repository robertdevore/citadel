# Kujo implementation report

Kujo implements Citadel's vault and encrypted catalog, classifications and compartments, policy and authorization, ingestion and examination, search, evidence and intelligence records, reports, scheduled workflows, exchange, diagnostics, CLI, and local HTTP API. The precision of the native boundary comes from the application calling fixed adapter operations over pipes. The HTML, CSS and JavaScript workstation uses the same scoped API.

The native adapter handles Argon2id, caller-bound authenticated streams, Ed25519 and recipient cryptography through libsodium. It also provides terminal echo control, private POSIX publication and file permissions, process supervision, macOS Office worker confinement with libarchive, and libcurl's per-connection authorization controls for optional research. The isolated document worker uses PDFKit for native PDF text and CoreGraphics and ImageIO for page previews. The optional OCR worker uses Tesseract and Leptonica inside the same sandbox profile. The semantic worker calls the installed Apple Natural Language model through Objective-C. Kujo controls import consent, derivative receipts, encrypted storage, source binding and semantic ranking, and supplies operating-system randomness, SHA-256, HMAC verification and bounded in-memory catalog encryption. [Capability audit](capability-audit.md), [vault format](vault-format.md), [research transport](research.md)

The implemented workflow uses Kujo Spec for acceptance contracts, Eval for deterministic gates, RunLedger for verification receipts, and Lens and Watchdog for optional synthetic workstation and diagnostics evidence. The application core ships as local Kujo modules without separate package dependencies. Public provider and ecosystem integration decisions are recorded in the audit. [Release assessment](release-assessment.md)

## Measured application source

Counts include all physical lines, including comments and blanks. Scope is the Git-tracked runtime source and assets under `src`, `adapters`, `ui`, and `desktop`, plus the `citadel` launcher. The measured revision is `1bd3060a190d731e6ca65f6339725bd7cd1486f2`. Documentation, tests, build tooling, generated artifacts, and bundled dependencies are outside this measurement.

| Language | Files | Lines |
|---|---:|---:|
| Kujo | 52 | 11,921 |
| C and C headers | 23 | 4,450 |
| Objective-C | 5 | 1,053 |
| JavaScript | 9 | 4,147 |
| CSS | 1 | 372 |
| HTML | 1 | 195 |
| POSIX shell | 1 | 24 |
| **Total** | **92** | **22,162** |

To reproduce the per-file counts from a checkout of the measured revision, run `git ls-files -z src adapters ui desktop citadel | xargs -0 wc -l`.

## Runtime gaps

The build needs an authenticated streaming API with caller-supplied context and a verification-only path that avoids named plaintext files. The catalog uses bounded encrypted objects because the runtime audit did not establish an encrypted SQLite contract for the database, write-ahead log and shared-memory files. The Office worker needs a supported, target-specific OS sandbox with bounded IPC and enforceable resource limits. Native interfaces or first-party packages for these capabilities would reduce the adapter surface. [Capability audit](capability-audit.md)
