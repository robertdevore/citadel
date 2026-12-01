# Kujo implementation report

Kujo implements Citadel's vault and encrypted catalog, classifications and compartments, policy and authorization, ingestion and examination, search, evidence and intelligence records, reports, scheduled workflows, exchange, diagnostics, CLI, and local HTTP API. The precision of the native boundary comes from the application calling fixed adapter operations over pipes. The HTML, CSS and JavaScript workstation uses the same scoped API.

The native adapter handles Argon2id, caller-bound authenticated streams, Ed25519 and recipient cryptography through libsodium. It also provides terminal echo control, private POSIX publication and file permissions, process supervision, macOS Office worker confinement with libarchive, and libcurl's per-connection authorization controls for optional research. The isolated document worker uses PDFKit for native PDF text and CoreGraphics and ImageIO for page previews. The optional OCR worker uses Tesseract and Leptonica inside the same sandbox profile. Kujo controls import consent, derivative receipts, encrypted storage, and scoped search, and supplies operating-system randomness, SHA-256, HMAC verification and bounded in-memory catalog encryption. See the [capability audit](capability-audit.md), [vault format](vault-format.md), and [research transport](research.md).

The implemented workflow uses Kujo Spec for acceptance contracts, Eval for deterministic gates, RunLedger for verification receipts, and Lens and Watchdog for optional synthetic workstation and diagnostics evidence. The application core ships as local Kujo modules without separate package dependencies. Public provider and ecosystem integration decisions are recorded in the audit. [Release assessment](release-assessment.md)

## Measured application source

Counts include all physical lines, including comments and blanks. Scope is Git-tracked runtime source and browser assets under `src`, `adapters`, and `ui`, plus the `citadel` launcher. Docs, test fixtures, tooling and generated artifacts are outside the count. Baseline `6ea0c87`.

| Language | Files | Lines |
|---|---:|---:|
| Kujo | 39 | 7,998 |
| C and C headers | 9 | 1,608 |
| JavaScript | 6 | 2,565 |
| CSS | 1 | 351 |
| HTML | 1 | 180 |
| POSIX shell | 1 | 24 |
| **Total** | **57** | **12,726** |

Reproduce the per-file counts with `git ls-files src adapters ui citadel | xargs wc -l`.

## Runtime gaps

The build needs an authenticated streaming API with caller-supplied context and a verification-only path that avoids named plaintext files. The catalog uses bounded encrypted objects because the runtime audit did not establish an encrypted SQLite contract for the database, write-ahead log and shared-memory files. The Office worker needs a supported, target-specific OS sandbox with bounded IPC and enforceable resource limits. Native interfaces or first-party packages for these capabilities would reduce the adapter surface. [Capability audit](capability-audit.md)
