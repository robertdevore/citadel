# Changelog

## 0.1.0 (2026-12-31)

- Ship unsigned Intel Mac disk images with a synthetic demo and optional English OCR.
- Remove live Analyst commands, API operations, provider probes and workers. Keep saved conversations, scripted examples, manual notes and existing citation history.
- Use `source-excerpts` for local exact retrieval. The API no longer advertises Analyst operations. Compartment policy rejects attempts to enable models.

## 0.1.0-alpha.2 (private testing)

- The local Analyst review now warns about relevance errors. Five additional evaluation questions cover conflicting readings, shipment direction and withheld evidence.

- Approved original exports now use a separate cleanup process to remove unpublished plaintext when the exporting process group dies. Power loss or a simultaneous cleanup failure can still leave a private staging file.

## 0.1.0-alpha.1

Private Intel macOS preview for synthetic data. See [tester instructions](docs/alpha-1.md).

- The workstation uses bundled Tabler icons across navigation, record views, dashboard panels, and common actions.
- The synthetic demo now includes versioned evidence, an illustrated evidence board, active mission tasks, workflow and diagnostics history, a report review, and a Courier delivery into the archive vault. [Demo walkthrough](docs/demo.md)
- Browser workstation URLs no longer contain the listener credential. Enter the separate access code in the workstation. JSON startup clients read `result.access_code` for the Authorization header. [Local API contract](docs/local-api.md), [privacy verification](docs/privacy-audit.md)

- Claim assessments, corroboration charts, and reports group originals with their recorded local redaction copies. [Verification](artifacts/release-eval-policy-verification.json)
- The local listener allows one bounded admission wait while preserving immediate protection status and emergency lockdown. Workstation searches honor the advertised retry delay and cancel on session lock. [Local API contract](docs/local-api.md), [performance evidence](artifacts/listener-load-verification.json)
- The CLI can start a managed background listener, return its verified loopback link, and stop it from another terminal. [CLI verification](artifacts/cli-verification.json)
- Mission plans have scoped task updates, workflow links, and immutable lifecycle history. [Mission verification](artifacts/mission-lifecycle-verification.json)
- Courier supports workstation review of passphrase and pinned-recipient packages, with provenance and duplicate import checks. [Courier workstation verification](artifacts/courier-workstation-verification.json)
- The Recovery panel reviews managed backup creation, resume, and rehearsal. It verifies restored evidence in a separate copy and moves keyboard focus to each review and receipt. [Recovery verification](artifacts/workstation-recovery-verification.json), [keyboard verification](artifacts/workstation-accessibility-verification.json)
- Intel builds support offline staging of reviewed native libraries. The desktop packager checks bundled library versions and accepts notices tied to exact dependency hashes. [Dependency verification](artifacts/native-dependency-upgrade-verification.json), [notice verification](artifacts/dependency-notices-verification.json)
- Optional Intel OCR has a verified private library directory for the checkout and a packaged notice for the exact embedded English model. [Checkout evidence](artifacts/checkout-ocr-dependency-verification.json), [OCR bundle evidence](artifacts/ocr-notices-verification.json)
- Optional OCR uses the stored orientation when reading camera JPEGs, including rotated and mirrored images. Search cites the recognized image segment against the preserved original. [OCR verification](artifacts/ocr-verification.json)
- Optional Relay synchronization supports signed device enrollment, reviewed encrypted batches, an authenticated mailbox with optional TLS, sibling reconciliation, and reviewed deletion. Groups can opt into scoped content keys that rotate when access changes.
- The Intel offline installation gate builds archived commits with process networking denied and restores a prior vault through a freshly copied desktop bundle's CLI.
- Analyst results and saved model turns include scoped timing and provider token counts when available.
- Analyst conversations now save scoped turns and sources, branch at saved versions, reset context, and support reviewed transcript export and deletion.
- The Analyst workstation previews an exact Public model request and produces a one-time terminal approval command.
- Analyst previews can select question-relevant passages later in retrieved originals while retaining exact evidence citations.
- The document inspector plays eligible H.264 MP4 and AAC-LC M4A previews from verified local memory.
- The document inspector plays bounded, authenticated WAV excerpts on demand with next and previous navigation.
- The inspector and image cards render bounded PNG, JPEG, GIF and TIFF previews on request from verified originals.
- Markdown search cites source sections, and code search cites exact lines. The workstation can open and highlight a matching verified section.
- XML and YAML imports now validate bounded input and cite exact source elements or top-level entries.
- JSON and CSV imports now validate format and attach source citations to individual members, items and records.
- Saved HTML and MHTML pages now yield inert, searchable sections tied to the preserved original.
- Searchable WAV, MP4, MOV and M4A metadata now carries audio or track citations backed by authenticated originals.
- Scoped EML and mbox processing preserves encrypted originals and indexes bounded, inert message headers and plain-text parts.
- Explicit ZIP intake preserves the archive and its members as linked evidence in one compartment commit.
- Annotated intelligence evaluation and separate live Ollama receipts. Both approved models failed the relevance gate.
- Release acceptance and compatibility documentation, a verified staged Intel macOS source install, and an expanded two-vault fictional demonstration.
- Bounded network worker admission, local operational diagnostics, opt-in Watchdog export, and native cryptographic and disk-pressure verification.

- Authenticated Overwatch imports with searchable aggregate text, evidence registration, linked findings, timeline events, and dossiers.
- Named CLI commands with generated help, protected stdin, explicit JSON output, and confirmation checks.
- Local API capability discovery, stable error codes, request rate limits, and compartment activity replay over JSON and SSE.
- Twelve scoped intelligence report templates, scheduled drafts, reviewed revisions, and policy-bound export.
- Document examination with processing receipts, source-bound annotations, inert PNG previews, and text, metadata, claim, and structured comparisons.
- Scoped intelligence visualizations, editable boards with evidence citation checks, and comparisons of immutable document versions.
- Eight built-in dashboard workspaces with encrypted compartment layouts, adjustable panels, and document preview comparison.
- Desktop-oriented command center with scoped status, 21 module views, and accessible display preferences.
- Versioned information views for record lineage, source provenance, policy, workflows, exchange, and backup receipts.
- Vault storage validation, configurable record and original-byte quotas, reviewed retention, and authenticated ciphertext compaction.
- Versioned encrypted backup manifests, resumable staging, backup health checks, and recovery rehearsals in a separate root.
- Encrypted Courier bundles with reviewed multi-record selection, redacted projections, verified small originals, and recipient import review.
- Controlled workstation terminal with typed commands, single-use approvals, and signed execution receipts.
- Credentialed foreground scheduling for fixed compartment workflows with encrypted receipts, cancellation, and policy-bound reauthorization.
- Persistent vault lockdown and offline policy, listener and approval revocation, configurable workstation inactivity lock, and cancellation of active analyst requests.
- The macOS desktop app can close its protected session and listener on sleep, session deactivation, or screen lock. The **Session Protection** menu changes those preferences immediately. [Desktop settings](docs/installation.md#intel-macos-desktop-development-bundle)

- Encrypted compartment lexical indexing, ranked exact, phrase and Boolean search, source-linked highlights, and workstation paging and cancellation.

- Isolated DOCX, XLSX and PPTX text extraction with authenticated source-part receipts and workstation file selection.
- Bounded PDF text extraction with page citations and on-demand page previews in the document inspector.
- Opt-in offline English OCR for scanned PDFs, PNGs and JPEGs, with source part citations and encrypted originals.
- Reviewed document excerpts and text redaction with range, pattern, entity and JSON field selectors, verified copies, and export through the existing approval workflow.
- Reviewed PDF region redaction with new raster-only PDF copies and verified file export.
- Fixed input handling for embedded JPEG scans in PDF preview, region redaction, and optional OCR on Intel macOS.
- Batch file, folder and drag-and-drop import with one catalogue commit and per-file provenance.

- Compartment and vault storage-key rotation with streaming re-encryption, format v2 migration and retryable retirement.

The current Intel macOS development candidate passed all 37 deterministic release checks in one run and restored a previous vault through the packaged CLI offline. Both tested Analyst tags remain below the live relevance and abstention gate. A verified patched Kujo runtime, independent review, signing, notarization, clean-host installation, and other platform checks remain open. [Candidate verification](artifacts/intel-development-candidate-verification.json), [intelligence evaluation](docs/intelligence-evaluation.md), [release gates](docs/release-gates.md)

## 0.1.0-dev

- Kujo CLI and loopback workstation on the Intel macOS development host.
- Authenticated encrypted vaults, compartment-scoped records, original evidence, exact retrieval, intelligence records, and signed activity checkpoints.
- Backup verification and restoration, passphrase rewrap, optional recovery token, scoped exports, and two Courier exchange modes.
- Constrained Ollama source selection and opt-in Overwatch aggregate ingestion.
- Synthetic demonstration, VM and application tests, release specification, and development benchmarks.
