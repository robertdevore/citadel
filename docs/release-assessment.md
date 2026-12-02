# Release assessment

Current maturity is a development milestone on Intel macOS. Production release gates remain open. [Release acceptance gates](release-gates.md) No outside security review, code signing, notarization, or platform certification has taken place. [Remaining work](roadmap.md)

## Verified scope

| Area | Evidence |
|---|---|
| Runtime and dependencies | Kujo 1.10.0 default VM with isolated imports and explicit capabilities. Apple Clang 17 builds the C adapter with compiler warnings treated as errors. The initial development build used libsodium 1.0.20, libarchive 3.8.5, and libcurl 8.7.1. [Updated native dependency evidence](../artifacts/native-dependency-upgrade-verification.json) |
| Cryptography and isolation | Tests exercise wrong passphrases, tampering, truncation, trailing bytes, object context mismatch, missing originals, passphrase rewrap, one-time recovery, signed checkpoints, recipient exchange, key pinning, and cross-compartment requests. |
| Storage and recovery | Synthetic multi-frame binary import, duplicate receipts, mode-0600 storage, encrypted backup with restoration into a new root, two serialized concurrent imports, and orphan detection. Checkpoint exercise includes complete rollback with and without the external anchor. |
| Policy and egress | Tests bind approvals to the payload, destination, scope, operation, policy version, and expiry. APIs reject a missing bearer, wrong authority or origin, and operations that require local filesystem or provider access. |
| Workstation | Chrome smoke exercises vault creation, compartment creation, text and file import, Office source-part inspection, search, original verification, and visible lock. Workstation renders imported content as text. |
| Intelligence | Synthetic cases exercise duplicate-source grouping, explicit contradiction, immutable revision history, dated event ordering, scoped retrieval, Overwatch, deterministic dossier generation, and rejection of fabricated citation numbers. |
| Model | The optional live Ollama check covers the local-only endpoint, Public-only payload, selection and abstention forms, and ticket consumption. Both installed model tags also ran the annotated selection benchmark. Relevance and abstention failures keep the model quality gate open. [Evaluation](intelligence-evaluation.md) |

Run `./scripts/verify` for the deterministic checks. The browser test requires Python Playwright and the installed macOS Chrome binary, and runs with `CITADEL_BROWSER_TEST=1 python3 tests/workstation.py`. The live-model test uses an installed local-only service and runs with `CITADEL_OLLAMA_TEST=1 python3 tests/integration.py CitadelTests.test_model_live_extracts_verified_references_only`. The Spec and Eval suite define the deterministic development gates. [Spec](../specs/development-gate.spec.yml), [Eval suite](../evals/intelligence.json)

Confirmed compartment policies can independently deny plaintext export and Courier creation. The verification fixture checks proposals, earlier approvals, simulation, and an independent compartment. Configuration backup and restore preserve the rules in the receiving vault. [Policy verification](../artifacts/release-eval-policy-verification.json)

The Relay restriction uses that same compartment policy to stop sends, outbound deletion propagation, outbox retrieval, and signing a pending batch for mailbox delivery. Local peer fixtures verify rejected and stale sends, inbound receipt signing, and acknowledgement of batches already delivered. Configuration recovery preserves the restriction. [Relay policy verification](../artifacts/release-eval-policy-verification.json)

The compartment network restriction denies new Analyst and provider probe requests, public collection authorization, and Relay mailbox transport. The fixture checks zero provider contact or research rate consumption in the restricted scope, stale consent after removal, and continued review in another Public scope. The loopback mailbox fixture verifies a scoped transport denial with installation-wide offline mode cleared. [Network policy verification](../artifacts/release-eval-policy-verification.json)

A confirmed compartment policy can suspend saved workflows, foreground intake, and scheduled research. Tests cover refused schedule creation and execution, independent scope activity, preserved manual review, and reauthorization after the policy is lifted. Configuration recovery preserves the setting. [Automation policy verification](../artifacts/release-eval-policy-verification.json)

## Storage-key rotation

Focused CLI checks cover compartment and vault rotation, multi-frame, empty and text originals, stable evidence identifiers, rejection of replayed old object ciphertext, backup compatibility, preserved ledger and Courier trust, credential retirement, aborted staging, and retry after an actual macOS immutable-file unlink failure. Run `./scripts/verify-legacy-format` from a Git checkout to create v1 vaults with the prior release commit, test both v2 upgrade paths, confirm the v1 program refuses v2, and verify historical checkpoints and peer identity. This evidence does not establish secure erasure of filesystem snapshots or backups.

## Office document processing

The tested worker is Intel macOS-specific. It uses libarchive’s seekable ZIP reader on memory, then Kujo’s bounded namespace-aware XML parser handles selected Office parts. The worker runs under macOS’s deprecated pure-computation profile, closes inherited descriptors beyond its two transport pipes, and receives no vault credentials. CPU and wall-clock bounds, per-part ZIP and XML limits, and sampled physical footprint supplement the sandbox. Sampled footprint is an operational limit rather than a kernel-enforced address-space ceiling. `./scripts/verify-document-sandbox` verified that fresh file opens and loopback connections were denied after the profile activated. Packaging and independent containment review remain production gates. [libarchive read API](https://github.com/libarchive/libarchive/blob/master/libarchive/archive_read_data.3), [Apple App Sandbox](https://developer.apple.com/documentation/security/app-sandbox)

The integration suite exercised Office content types, declared worksheet and slide order, compressed originals above the ordinary text preview limit, formula omission, original and segment digests, compartment isolation, traversal, symlink and duplicate archive entries, declared expansion limits, external relationships, and XML DTD rejection. The workstation tests verified its authenticated selected-file path and source-part display.

## Private retrieval

Fixtures cover literal punctuation, Unicode offsets, overlapping phrases, ranked Boolean filtering, duplicates, entity and date filtering, provenance, paging, and locked compartment isolation. Index tests cover legacy scan parity, incrementally indexing immutable revisions, confirmation, deletion with fallback, rebuild, source and payload corruption rejection, and finite query budgets. The workstation exercises marked excerpts and canceling a pending search. Reproduce the lexical benchmark with `kujo run scripts/search-benchmark.kujo`. [Lexical search benchmark](../artifacts/search-benchmark.json)

Optional semantic and hybrid search use the Intel macOS English sentence model. A synthetic paraphrase ranked a source whose relevant text appeared on the second PDF page. The CLI fixture verifies source provenance, confirmation, incremental coverage, index encryption at rest, offline behavior, lock denial, and removal of live derived vectors after reviewed deletion. The browser fixture exercises retrieval through the local API while maintenance remains a CLI operation. Larger and multilingual corpora, ranking thresholds, and portability require independent measurements. [Operator commands](operations.md#optional-semantic-and-hybrid-search)

Both semantic and hybrid ranked the intended source first for six synthetic paraphrases. Exact mode returned none of the six intended sources. Median cold CLI calls were 489 ms for semantic and 464 ms for hybrid on the Intel development host. The small fixture measures explicitly constructed cases. The evidence includes every query, source, rank and observed latency, plus the packaged worker and release-gate receipts. [Semantic retrieval evidence](../artifacts/semantic-retrieval-verification.json)

A second evaluation used 20 labeled queries across two synthetic corpora with similar distractors, contradictory observations, duplicate copies, and a matching source in a different compartment. The final policy reduced hybrid false positives in the 11-query comparison from 34 to 0 at five results, while recovering 7 of 8 relevant records. Semantic search preserved 5 of 8 relevant records and reduced false positives from 5 to 0. The higher similarity threshold tested first recovered fewer relevant sources and was discarded. The final threshold was selected after that comparison, so these results measure development behavior. A request for the lift’s load capacity in the calibration corpus still surfaced related sources without a certified capacity. The next quality gate needs independently labeled examples. [Retrieval quality comparison](../artifacts/retrieval-quality-verification.json)

## Session protection

The verification exercises selected and global lockdown across CLI invocations, passphrase reauthorization, revoked approvals and listener tokens, and fail-closed handling of malformed or dangling root policy state. The API fixture holds the ordinary request lock while checking that status and authenticated lockdown still work. Chrome verifies local and persistent locking, preview removal, and the idle deadline after an elapsed-time jump.

The synthetic loopback model fixture verifies ordinary inference, stale consent rejection, and termination during both offline activation and lockdown. The local-only Ollama smoke also passed. Offline operation preserves local vault access. Clean-host offline distribution remains open. [Session protection verification](../artifacts/session-protection-verification.json)

The packaged AppKit fixture dispatches synthetic sleep, session deactivation, and screen-lock notifications. Each event leaves the listener running with its preference disabled. With the preference enabled, it discards the WebKit view and startup credentials, stops the listener process, and closes its port. Physical macOS event delivery remains open for verification. [Desktop lock verification](../artifacts/desktop-system-lock-verification.json)

The native **Session Protection** menu applies both lock preferences immediately. The packaged fixture invokes the actual menu actions, checks the menu state and saved values in an isolated preference domain, and exercises the synthetic events with the resulting settings. [Desktop protection settings verification](../artifacts/desktop-protection-settings-verification.json)

## Scoped foreground automation

Fixtures cover exact workflow permissions, same-compartment inputs and outputs, offline scheduling, concurrent attempts to claim the same occurrence, authenticated cancellation while the ordinary vault lock is held, tampered-evidence failure receipts, policy reauthorization, and restored-root scheduling opt-in. A terminal fixture drives the credentialed watcher, checks that the prompt suppresses echo, and verifies that lockdown stops it. Scheduled record retention preserves evidence referenced by retained records, records the result with the catalog change, and stages originals for separate compaction. A bounded foreground backup schedule creates independent full snapshots inside a reviewed private destination. Foreground document intake imports new or changed files from a reviewed private folder, applies the scope classification floor, and skips retained matching originals. An opt-in semantic index workflow verifies and publishes a bounded batch of local vectors with its completion receipt. Unattended credential custody and external workers remain open. [Automation verification](../artifacts/automation-verification.json)

## Controlled terminal

The CLI fixtures verify exact approval binding, one-time use, compartment isolation, policy and lockdown invalidation, selected Office processing, automation permission disclosure, and signed results, including a failed backup. An elapsed-time fixture submits the original plan after `expires_ms` and verifies that the ledger records no admission. The API fixture rejects shell and backup proposals and rejects reuse across listeners and CLI. Chrome exercises operator review of an agent proposal, executes scoped search and a selected Office import, and displays the signed receipt. External worker integration and independent security review remain open. [Terminal verification](../artifacts/terminal-verification.json)

## Courier bundle exchange

The passphrase fixture exports a redacted document with dependent claim and dossier records. It verifies policy rejection for a restricted source, selection closure, request replay rejection, fresh review after lockdown, classification floors, mapped references, and duplicate-package rejection. The recipient fixture verifies the pinned sender and destination, rejects a modified signature, and preserves an exact Office original through destination evidence verification. Near-limit synthetic bundles opened in both encryption modes, and an over-limit projection was rejected.

The workstation selects scoped records and their dependencies, reviews redaction and attachment projections, and creates encrypted packages after confirmation. Chromium verified passphrase download and file import, pinned recipient exchange, destination classification, duplicate detection, and original provenance. The packaged Intel WebKit smoke verified that the Courier script loads. Release evidence covers all 35 cases across the initial run and scoped rechecks after browser startup failures and timeouts. Native Save As, larger streaming packages, and independent cryptographic review remain open. [CLI Courier verification](../artifacts/courier-verification.json), [Workstation verification](../artifacts/courier-workstation-verification.json)

## Backup and recovery

The recovery fixtures verify the encrypted manifest, ciphertext byte budget, snapshot age reporting, and checkpoint ancestry. They reject missing, truncated, and exchanged manifests, as well as a checkpoint newer than the backup. A failed transfer stays outside the final vault namespace. Resume retains verified files, removes a simulated interrupted-write temporary, and rejects unrelated staging contents without removing them. The recovery-token rehearsal reopens the separate restored copy with its replacement passphrase and preserves the live vault.

The workstation Recovery panel uses private storage locations configured at listener startup. The API fixture verified that approvals reject another listener, a changed live catalog, a changed source manifest, and replay. Chromium created and verified a backup and rehearsed restoration into a separate copy. The fixture verified the restored original and compared the live encrypted catalog before and after rehearsal. The packaged Intel app passed WebKit startup and the managed Recovery API fixture. [Workstation Recovery verification](../artifacts/workstation-recovery-verification.json)

The Recovery panel accepts an optional maximum age in whole days and shows the age from the authenticated backup manifest. The API fixture verified that a backup beyond the chosen limit is marked stale while its original still verifies. The Chromium fixture confirmed the submitted limit and verification receipt. [Backup age verification](../artifacts/workstation-recovery-verification.json)

Managed backup and rehearsal reviews bind the selected original-ciphertext limit. The API fixture rejected changed limits after review and confirmed that over-budget transfers left their slots unpublished. Resume recovered the limit from the authenticated staging plan and rejected a replacement limit. Chromium submitted the reviewed byte limit. [Backup limit verification](../artifacts/workstation-recovery-verification.json)

Verification and restore can optionally require a versioned manifest. The CLI fixture rejected an unmanifested source before writing a restore destination, applied the byte limit to legacy verification, and preserved legacy restore with the default policy. The Recovery panel exposes strict verification and reports the encrypted vault format version. [Format compatibility verification](../artifacts/recovery-verification.json)

CLI incremental backup builds a self-contained snapshot with copy-on-write clones of matching ciphertext where the filesystem supports them. The fixture verified a clone on APFS, ordinary copies on HFS+, independent restore from both, and rejection of damaged cloned bytes before publication. [Incremental backup verification](../artifacts/recovery-verification.json)

Managed Recovery can select an earlier completed slot for incremental backup. The approval binds its catalog and manifest. The API fixtures rejected a changed selection or manifest and accepted a base with an earlier passphrase. Chromium submitted the reviewed slot and displayed the APFS clone count. [Managed incremental verification](../artifacts/workstation-recovery-verification.json)

The compartment backup CLI reencrypts one unlocked compartment into a versioned archive with a fresh vault identity. The fixture restored it to a separate root and verified the selected original and classification, source scope exclusion, independent Courier identity, and empty automation state. It rejected a locked scope and insufficient byte budget. [Compartment backup verification](../artifacts/recovery-verification.json)

Selective restore authenticates the entire versioned backup and reencrypts one unlocked compartment into a new live vault. The CLI fixture verified source checkpoint ancestry and restored with a recovery token and fresh passphrase. It rejected corruption in an excluded compartment, locked selection, unmanifested sources, overlapping paths, and insufficient verification or output budgets. The read-only HFS+ fixture verified a selectively recovered original and checked that the source disk image was unchanged. [Selective restore verification](../artifacts/recovery-verification.json)

The backup retention planner authenticates every supplied snapshot before applying age and keep-latest rules. The fixture verified an incremental and earlier full backup with different credentials, retained the newest version, and rejected a duplicate manifest identity, corrupt originals, legacy snapshots, and an inventory over its byte limit. [Retention verification](../artifacts/recovery-verification.json)

Explicit retirement reauthenticates the reviewed inventory under snapshot locks and moves one eligible version to private quarantine on the same filesystem. The fixture rejected a corrupt keeper, changed review, replacement directory, and existing quarantine path. A pair of concurrent confirmations moved the snapshot once, and a clean restore verified the quarantined original. The foreground watcher applies the confirmed age and count policy across a bounded session. Its fixture quarantined the oldest two versions in order, preserved the newest, and verified both quarantined copies. Unattended enforcement and reclaiming quarantine space remain open. [Retirement verification](../artifacts/recovery-verification.json)

Portable recovery kits encrypt an existing recovery token with an independent passphrase and bind it to a verified backup. The fixture used the kit to restore an exact copy into a clean vault root after live token revocation. It rejected a different backup of the same vault, an altered kit, and a wrong kit passphrase. [Portable kit verification](../artifacts/recovery-verification.json)

Evidence backup and record-level restore accept an explicit selection from an unlocked compartment. The fixture preserved the selected original, note references, and revision history under independent keys. It rejected missing references and corruption in an unselected original of the full backup. [Selective evidence verification](../artifacts/recovery-verification.json)

Configuration backup preserves vault and compartment settings in an independently encrypted archive with empty compartments. The fixture restored the archive and also recovered settings directly from a verified full backup. It checked storage limits, archived status, locked compartments and retention, fresh identity, and exclusion of source records, recovery credentials, schedules, and model authorization. [Configuration backup verification](../artifacts/recovery-verification.json)

Verified backup replication copies an authenticated versioned snapshot to a confirmed private destination without changing its backup ID or encrypted manifest. The fixture resumed a staged copy and restored it with the original recovery kit. A separate test copied a read-only HFS+ backup to a different mounted filesystem without changing the source image. [Replica verification](../artifacts/recovery-verification.json)

Recovery diagnosis reports the first failed verification phase and optionally checks a full-restore slot. The fixture distinguished an unavailable source, credential rejection, an authenticated byte-limit failure, manifest and original damage, checkpoint rejection, and both staged and finalized destination conflicts. The check left the destination untouched and returned bounded messages without paths or credentials. [Recovery diagnostic verification](../artifacts/recovery-verification.json)

Managed Recovery displays the relevant diagnostic for a failed verification and applies the selected ciphertext limit. The local API fixture rejected caller-provided paths, recovery kits, and invalid slots. A focused Chromium run used the real listener and a pre-seeded backup to verify diagnostic rendering, receipt focus, passphrase clearing, and a successful retry. The DOM fixture also checked fallback with an older listener. The broader keyboard flow covering backup creation, verification, and rehearsal still needs a new passing run. [Managed Recovery verification](../artifacts/workstation-recovery-verification.json)

The legacy-format script exercises backup and restore of a vault created by the prior v1 client and opens the restored copy again with that client. A separate Intel macOS fixture mounted an HFS+ disk image read-only, verified checkpoint ancestry, rehearsed recovery, and restored with a recovery token. It confirmed that both copies could authenticate the original, the source image and live vault stayed unchanged, and the source needed no lock file. Read-only coverage is limited to the tested HFS+ image. Incremental snapshot chains, automated retention, and remote backup transport remain open. [Recovery verification](../artifacts/recovery-verification.json)

## Catalog validation and maintenance

The schema fixture rejects dangling and cross-scope references, an invalid classification, a corrupt object digest, and an object listed as both live and retired. CLI fixtures verify record and original-byte quotas across text, selected files, native streaming files, and Courier imports. The deletion fixture checks stale and cross-scope approval rejection, lexical index pruning, and compaction limited to authenticated retirement entries. Retention protects transitive references and rechecks new dependencies before applying a reviewed batch. The legacy compatibility script validates a real prior-release v1 catalog.

Physical disk quotas, automated retention, and an encrypted paged database for larger catalogs remain open. [Storage maintenance verification](../artifacts/storage-maintenance-verification.json)

## Unified information model

The CLI exposes all 23 versioned information types over the vault records and authenticated workflow, exchange, and backup receipts. Live synthetic examples of every type validated against the published envelope. The fixtures cover immutable lineage, provenance assigned by the writing operation, original and derived digests, scope denial, and protected administrative field omission. The compatibility script exercises the model on a vault created by the prior v1 client and verifies that missing historical metadata remains unknown.

The workstation inspector uses the information model for provenance and revision labels. Independently authored artifact, source, and evidence lifecycles remain open. [Information model verification](../artifacts/information-model-verification.json)

Claim assessment counts original records and their locally reviewed redaction copies in the same group. Existing SHA-256 groups remain available. Reports and corroboration charts use the lineage counts. The targeted Intel release Eval verified transitive local redactions, a source group present on both sides of a claim, and compartment denial. [Corroboration verification](../artifacts/release-eval-policy-verification.json)

A corroboration check grouped the binary original and a separate unredacted Courier text copy using the pinned sender's reported original digest. The passphrase-only and redacted imports had different stored digests and remained distinct. The assessment still treats independence as unverified. [Courier corroboration receipt](../artifacts/release-eval-policy-verification.json)

The Relay fixture grouped an authenticated text projection with a separately imported binary original on a second local vault. Their stored SHA-256 digests differed. The source grouping used the enrolled sender's reported original digest and left independence unverified. [Relay corroboration receipt](../artifacts/release-eval-policy-verification.json)

## Workstation command center

The command center presents recent records, compartment activity, storage usage, classification, due workflows, and current approvals from authenticated data. The API fixture verifies a real due workflow and pending approval and checks that another compartment’s content stays outside the projection. The workstation tests cover 21 module destinations, keyboard navigation and focus, persisted display preferences, narrow-screen navigation, and protected context removal on lock. Chrome renders were inspected at 1440 and 390 pixels.

Eight built-in workspaces support scoped panel selection, ordering, half or full widths, saved layouts, and restoration of the default workspace. Layout state lives in the encrypted compartment catalog and revision checks reject stale edits. The Analyst and Research workspaces compare extracted previews of recent documents in scope. The Vault Management workspace reports the latest recorded completed backup. [Command center verification](../artifacts/command-center-verification.json), [Workspace layout verification](../artifacts/workspace-layout-verification.json)

Provider process telemetry and continuous backup-media monitoring remain open.

## Mission lifecycle

The CLI and workstation manage plans, task assignment and resolution, review, and archival. Each accepted edit writes a new scoped revision and ledger entry. The integration fixture checks all nine lifecycle states, same-compartment workflow and evidence links, classification inheritance, concurrent edits from the same version, and generation of a briefing from the linked evidence. Chromium verifies editing and opening immutable history. The Intel package opened a draft from an earlier build and restored its updated task history and verified original from backup. Mission lifecycle state and task metadata stay local to the vault. Parallel mission orchestration and independently signed review decisions remain open. [Mission verification](../artifacts/mission-lifecycle-verification.json)

## Intelligence visualizations and boards

Graph and Timeline offer 15 datasets drawn from authenticated records, workflow receipts, and the activity ledger. The workstation supports source inspection, filtering, zoom for network drawings, and keyboard-accessible records and connections. Sources are scoped to the active compartment. The board editor persists user-defined positions and manual links in the encrypted compartment catalog. Evidence citations come from stored references, with on-demand verification of cited originals. Document version imports preserve the original record and inherit the predecessor's classification. The graph view compares recorded versions side by side. [Visualization verification](../artifacts/visualization-verification.json)

Image cards offer verified PNG, JPEG, GIF and TIFF previews on request. Embedding subgraphs and larger-corpus visualization performance measurements remain open.

## Document examination

The document inspector presents processing receipts and source-part text, metadata, digests, classification, related evidence, linked intelligence records, and extracted candidates. Notes can reference the whole document or a verified character range in one immutable version. The inspector, Graph, and dashboard share text, metadata, claim, and structured-data comparisons. A Chromium fixture found an older document by title, loaded the remaining dashboard choices in two requests, and compared two earlier documents within the active compartment. Browser validation also covered literal markup, authenticated PNG rendering, and clearing protected views on lock. [Document examination verification](../artifacts/document-examination-verification.json)

The inspector renders individual PDF pages on request with previous and next controls. Each response contains rasterized page content from the authenticated original. The API sends the image with `Cache-Control: no-store`, and Citadel creates no disk cache for page previews. The optional OCR worker marks recognized segments in the processing receipt. Broader entity and claim extraction remains open.

The image preview worker uses Image I/O after sandbox activation to read an image, a selected GIF frame, or a selected TIFF page. It redraws the pixels into an sRGB bitmap and encodes a new PNG without copying source metadata. Tests covered source verification, oversized and malformed input, and scoped inspector and board display. The inspector provides keyboard controls and a live position indicator for TIFF pages and GIF still frames. GIF playback starts only on request and advances once through verified stills. The worker bounds frame delays between 150 milliseconds and 10 seconds. Chromium verified GIF compositing for offset frames, restore-to-previous disposal, and playback cancellation. The Intel package rendered both TIFF pages through the bundled CLI and native worker and verified the original afterward. A windowless macOS `WKWebView` using the desktop app's nonpersistent configuration verified TIFF navigation, focus, GIF composition and playback, and cancellation on document change and lock. Physical desktop keyboard input and assistive technology remain open. [Apple Image I/O GIF properties](https://developer.apple.com/documentation/imageio/gif-image-properties), [image preview Eval suite](../evals/image-previews.json), [image preview verification](../artifacts/image-preview-verification.json), [TIFF preview verification](../artifacts/tiff-preview-verification.json)

On macOS, enable the embedded engine check with `CITADEL_NATIVE_WEBKIT_TEST=1 python3 tests/workstation.py WorkstationTests.test_embedded_webkit_tiff_and_gif_previews`. Enable both `CITADEL_NATIVE_WEBKIT_TEST=1` and `CITADEL_BROWSER_TEST=1` for the complete image preview Eval suite.

## File and directory batch intake

The CLI accepts explicitly selected local paths and directory trees. The native reader checks each path component without following symbolic links and checks source size and timestamps while sealing. The authenticated workstation accepts groups of user-selected files, folder selections and dropped files. A batch publishes the records together and adds one activity entry. Synthetic checks exercised duplicate detection, inherited classification, scoped retrieval, rollback on invalid inputs and storage quotas, and rejection of local paths by the browser API. [Batch intake verification](../artifacts/batch-intake-verification.json)

Explicit ZIP intake preserves the encrypted archive and adds its regular files as separate scoped records in the same commit. The isolated worker enforces entry count, directory depth, allowed paths, and expansion limits before any member is registered. Member evidence verification also authenticates the archive. [ZIP intake Eval suite](../evals/zip-intake.json), [ZIP intake verification](../artifacts/zip-intake-verification.json)

## Email document processing

The document worker extracts selected headers and bounded, inline plain text from eligible EML messages and classic mbox files. It keeps derived sections tied to the message ordinal and the digest of the encrypted original. HTML, attachments and unsupported MIME parts stay outside the searchable body. Malformed and oversized inputs retain their original evidence. [Email release Eval suite](../evals/mail.json), [Email processing verification](../artifacts/mail-processing-verification.json)

## Audio and video metadata

The host authenticates every frame of a media original, including bytes outside the parser's samples. The isolated worker receives bounded file edges and emits searchable audio or container and track sections. One synthetic MP4 placed its movie header after a 17 MiB media payload. The native fixture rejected tampering in the unsampled region. The release covers metadata from supported WAV, MOV, MP4 and M4A sources. [Media release Eval suite](../evals/media.json), [media metadata verification](../artifacts/media-metadata-verification.json)

For WAV playback, the isolated worker receives the authenticated original and builds a fresh PCM excerpt from the requested frame range. The workstation restricts its media source to in-memory blob URLs and revokes the active URL when the excerpt changes, the inspector closes, or the workstation locks. Chromium exercised playback and revocation. Both Intel package variants returned the expected canonical WAV. [Content Security Policy media sources](https://www.w3.org/TR/CSP3/#directive-media-src), [WAV preview verification](../artifacts/audio-preview-verification.json)

Eligible H.264 MP4 and AAC-LC M4A playback uses an authenticated derivative. The worker rejects external data references and out-of-container sample offsets and clears recognized metadata and unused media padding without moving sample locations. Chromium verified the assembled derivative digest before playback and exercised both codecs. MOV, fragmented containers, and broader codec and browser compatibility remain open. [QuickTime sample descriptions](https://developer.apple.com/documentation/quicktime-file-format/sample_description_atom), [movie preview verification](../artifacts/movie-preview-verification.json)

## Saved web pages

The isolated worker reads HTML with the operating system's libxml2 and denies external parser resource loads. It emits inert text sections, with optional title and image descriptions. MHTML yields only its selected root HTML page. The tests recovered text from a synthetic page captured by Chromium and observed no attempt to fetch fixture resources during import or workstation examination. The encrypted original remains independently verifiable. [Saved pages Eval suite](../evals/web-pages.json), [Saved pages verification](../artifacts/web-page-verification.json)

## Structured JSON and CSV

The isolated worker validates UTF-8 CSV and JSON and identifies numbered source spans. The service checks the returned text against the authenticated original and records digests for each span. The CLI tests verified Unicode offsets, quoted multiline CSV records, duplicate JSON keys, and reviewed field redaction on an imported JSON file. Chromium displayed inert text and verified the source citation and original evidence. [Structured intake Eval suite](../evals/structured.json), [Structured intake verification](../artifacts/structured-intake-verification.json)

## Structured XML and YAML

The isolated worker uses the macOS Expat parser for bounded XML and libyaml events for bounded YAML. It blocks XML document type declarations and uses YAML's lexical nodes as inert data. Source citations retain exact element or top-level entry spans, including Unicode and original line endings. The desktop packages relocate libyaml into the bundle. [XML and YAML Eval suite](../evals/xml-yaml.json), [XML and YAML verification](../artifacts/xml-yaml-verification.json)

## Markdown and source-code citations

The isolated worker indexes bounded Markdown sections and physical source-code line spans. The record preserves the authenticated original and exact searchable text. Chromium opens an authenticated section from a search hit and displays the source as inert text. Code citations include exact inclusive line numbers, including matches that cross section boundaries. Both Intel desktop variants passed the packaged fixture. [Source citation Eval suite](../evals/source-citations.json), [source citation verification](../artifacts/source-citations-verification.json)

## Reviewed redaction

The workstation and CLI prepare and verify redacted text from scoped originals. Redaction can select an excerpt, remove repeated manual selections, match literal and regular-expression patterns, resolve scoped entity names, or remove nested JSON fields. Confirmation creates a separately encrypted artifact with inherited classification and a private history receipt. Text and Courier export verify the derivative and use the regular approval gates. Local text-file export writes the derivative bytes. Courier omits original attachments and private redaction history for these artifacts. [Redaction verification](../artifacts/redaction-verification.json)

The local CLI supports explicit declassification of a separately encrypted redacted text copy. Confirmation binds the reviewed text, target level, reason, current compartment policy, and vault session. The activity chain records the decision against the copy, whose private receipt links it to the source. The fixture confirms that export policy protects the source and applies the compartment floor to the copy. [Declassification verification](../artifacts/redaction-verification.json)

PDF region redaction renders a bounded, new PDF from overwritten pixels in the document worker. The saved PDF retains page order and rendered layout and contains one raster image per page. The preview is rendered from the exact candidate PDF, and file export verifies the approved bytes. The Intel build now previews, redacts and optionally recognizes text in the embedded JPEG (`DCTDecode`) scan that previously stopped the child. The worker initializes its own executable bundle metadata before confinement and reads the PDF after confinement. The same startup path still rejects fresh file opens and loopback connections. Image-only output, font coverage, and page and byte caps limit use on dense or large documents. Higher-resolution output and broader structured-file formats remain open. [PDF region verification](../artifacts/pdf-redaction-verification.json), [JPEG scan verification](../artifacts/pdf-jpeg-compatibility-verification.json)

Run the scoped redaction, Courier and Chromium checks with the same Eval entry used for the main release suite.

```sh
CITADEL_BROWSER_TEST=1 kujo run --isolated-imports "$eval_entry" run evals/redaction.json --policy-stage release --output-dir .state/citadel-redaction-eval --json
kujo run --isolated-imports "$eval_entry" verify-manifest --output-dir .state/citadel-redaction-eval --json
```

## Intelligence reporting

The workstation and CLI generate 12 compartment-scoped report types. Reports carry immutable revisions, bounded citations, explicit reporting periods, and recorded review decisions. Policy-bound foreground schedules generate drafts in the same compartment. The existing Analyst approval flow can contribute source excerpts to a deterministic report. Approved revisions export through single-use format and digest authorizations or reviewed Courier packaging. [Reporting verification](../artifacts/reporting-verification.json)

The Intel macOS CLI exports approved reports as selectable-text PDFs. It returns base64 and a SHA-256 of the decoded PDF bytes. The renderer lays out the report in memory and normalizes PDF timestamps and document IDs so approval can reproduce the preview. [PDF layout APIs](https://developer.apple.com/library/archive/documentation/StringsTextFonts/Conceptual/CoreText_Programming/LayoutOperations/LayoutOperations.html)

Run the reporting release checks after building Citadel and installing Chromium test dependencies. Both cases require a completion marker, so a skipped browser fixture fails the gate. [Reporting Eval suite](../evals/reporting.json)

```sh
CITADEL_BROWSER_TEST=1 kujo run --isolated-imports "$eval_entry" run evals/reporting.json --policy-stage release --output-dir .state/citadel-reporting-eval --json
kujo run --isolated-imports "$eval_entry" verify-manifest --output-dir .state/citadel-reporting-eval --json
```

Unattended scheduling and free-form AI drafting remain open.

## Local API v1

The authenticated loopback API advertises its operation and route contract from its allowlist. It returns versioned errors for invalid envelopes, authorization failures, oversized bodies, throttling, and concurrent state requests. The activity API verifies the ledger and returns compartment-only pages over JSON or bounded SSE replay. The workstation uses scoped cursors to refresh activity. Tests cover bearer revocation, rate refill, error codes, scoped pagination, and replay exclusion of outside events. [Local API verification](../artifacts/local-api-verification.json)

Remote access and persistent event subscriptions remain open.

## Kujo CLI

The CLI exposes named groups with generated help, protected stdin, native passphrase prompts, explicit confirmations, and machine-readable exit reasons. Human output omits protected result data. Explicit JSON output, legacy JSON commands, and the earlier approval paths remain available. Foreground startup supports a JSON readiness envelope. [CLI verification](../artifacts/cli-verification.json)

`citadel start --managed` supports cross-terminal shutdown through a private Unix socket for the selected data directory. `citadel start --background` detaches the managed listener and returns its link after verifying the new instance on loopback. [CLI verification](../artifacts/cli-verification.json)

## Overwatch exchange

Citadel verifies authenticated Overwatch 0.1.0 exports, preserves the approved envelope as encrypted evidence, and registers searchable aggregate text, dossiers, findings, timeline events, and category-based asset observations. Linked findings resolve matching primary evidence packets within their compartment. Import tests cover the producer's fixture, independent packet verification, class inheritance, duplicate detection, and failure before publication when the record quota is too small. [Overwatch verification](../artifacts/overwatch-exchange-verification.json)

Scheduled imports and automatic producer-to-recipient retention propagation remain open.

## Public-source research

Each source requires a Public compartment, reviewed terms, and confirmation of the exact URL and schedule through the Information Firewall. Collection preserves response bytes as encrypted evidence with provenance, content digest, history, and change detection. Automated verification covers the transport rules, consent and revocation, and a deterministic worker-to-vault fixture. A live Intel macOS smoke downloaded the public text of RFC 9309 and verified the stored original. The live smoke runs only when explicitly requested with `python3 tests/research_snapshot.py ./citadel --live`. [Research verification](../artifacts/research-verification.json)

Larger snapshots, independent native containment review, and platform packaging remain open.

## Extension interfaces and synchronization

The Relay CLI verified separate device and authority identities, compartment grants, encrypted membership handoff, and signed one-use device challenges on three synthetic vault roots. A restored authority must confirm an externally trusted membership head before acting, and restored challenges are discarded. [Membership verification](../artifacts/relay-membership-verification.json)

The record transfer fixture uses two independently initialized local vault roots in offline mode. Both endpoints review the batch under their current compartment policy. The test verifies recipient sealing, original digests, remapped source references, replay-safe receipts, stale membership denial, replica reuse, and preservation of conflicting sibling revisions. A restored outbox cannot resume its old chain. [Transfer verification](../artifacts/relay-transfer-verification.json)

The mailbox fixture interrupted an upload, retried it, abruptly stopped the listener, and recovered the queued ciphertext after restart. It exercised signed delivery, route revocation, scoped receipt processing, and offline refusal. The optional Caddy TLS gateway carried the full exchange between separate synthetic vaults on the Intel host. The client rejected an untrusted certificate and a trusted certificate for a different name. Independent two-host deployment and bulk transfer remain open. [Mailbox verification](../artifacts/relay-mailbox-verification.json), [TLS verification](../artifacts/relay-tls-verification.json)

The keyed fixture upgraded an established group, revoked a device, and verified that only its affected compartment key rotated. Before receiving the new key, the remaining peer could not open the current batch. After accepting the new membership, it verified the original digest and returned a keyed receipt. A VM fixture held the capsule seed constant and verified that the former scope secret could not open current content. The mailbox fixture also exercised keyed batches and tombstones over the TLS gateway. [Rotation verification](../artifacts/relay-key-rotation-verification.json)

The source and packaged Relay fixture exercised operator-reviewed reconciliation with two immutable sibling parents. It verified write-grant enforcement, review binding, classification inheritance, both version graph edges, and encrypted re-import with remapped parents. Cross-writer identity matching and automatic reconciliation remain open. [Reconciliation verification](../artifacts/relay-reconciliation-verification.json)

The Relay deletion fixture reviewed and queued a tombstone for an acknowledged source version, then verified replay, removal from search, and conflict retention when a recipient edited a target after review. The mailbox fixture also carried a tombstone and its receipt through the TLS gateway. Recovery, backup copies and other recipients remain separate. [Deletion verification](../artifacts/relay-deletion-verification.json)

## Threat and privacy review

The formal threat model traces the loopback and CLI interfaces, scoped catalog and objects, worker delegation, transfers, and backups. The accompanying privacy audit identifies the durable and transient exposure points and the controls available to operators. Synthetic canaries verified that live vault and backup files contained no matching plaintext titles, passphrases, document bodies, annotations, or indexed terms. Local responses set `no-store`, same-origin resource policy, and a browser permissions policy that denies programmatic clipboard access and hardware capture. [Threat model](threat-model.md), [privacy audit](privacy-audit.md), [verification receipt](../artifacts/security-privacy-verification.json)

The Analyst fixture verifies role separation, Public-only retrieval, rejection of action-shaped provider output, fabricated citation indices, and altered sources. The supervised loopback fixture also verifies that rejected output produces no draft or other record. The validation constrains which evidence crosses the worker boundary. An approved model can misjudge the relevance or trustworthiness of an allowed excerpt. Independent review and broader adversarial evaluation remain release gates. [Analyst security fixture](../tests/analyst_security_test.kujo)

The workstation displays the exact Public model payload, scope, destination, expiry, and original source receipts before the operator can take the review to the terminal. The named CLI rechecks the payload and source receipts and consumes the ticket once. A synthetic provider received exactly one byte-matched request after confirmation. Chromium exercised preview and discard while observing only local workstation requests. [Analyst review verification](../artifacts/analyst-review-verification.json)

The saved conversation fixture verifies independent, document-linked and mission-linked histories. It preserves version and branch references, bounds model retrieval to an expressly selected subject, and saves exact citations or abstention after terminal approval. Chromium created, searched, reset, branched and reviewed deletion of a document conversation. Export used the existing approval path and returned the same reviewed transcript. [Conversation verification](../artifacts/conversation-verification.json)

On an Intel Core i7-9750H with 16 GiB RAM and Ollama 0.40.19, one approved synthetic request per model used one excerpt, a 2,048-token context setting, a 160-token generation limit, and `keep_alive: 0`. Ollama reported 118 input tokens and six output tokens for each run. Citadel measured 4.009 seconds for the 1.5B tag and 9.533 seconds for the 3B tag. Reported model load took 2.591 and 6.403 seconds respectively. These single-request measurements describe the tested host and payload. [Analyst timing receipts](../artifacts/analyst-performance-verification.json)

An optional Intel macOS check verifies installed executable and library digests against a trusted manifest and checks the platform volume seal. Tests used a generated inventory to check exact matching and rejection of modified or missing digests. Provenance for distributable dependencies and signed release artifacts remains open. [Verification procedure](operations.md#verify-installed-executable-dependencies)

The earlier native adapter linked XZ 5.8.3 through libarchive. The upstream advisory identifies 5.8.4 as the fixed release. The Intel follow-up staged XZ 5.8.4, libarchive 3.8.11, and libsodium 1.0.22 from checksum-pinned archives under process network denial. The packager checks the bundled versions of all three and rejects versions below their floors. The rebuilt app passed the standard desktop smoke and the packaged CLI restored a vault backed up by the separately linked previous build. The installation sandbox denied access to the staging and Homebrew dependency paths. [Dependency verification receipt](../artifacts/native-dependency-upgrade-verification.json), [XZ advisory](https://github.com/tukaani-project/xz/security/advisories/GHSA-5qpq-xqfv-j9pg)

The standard Intel bundle was also built with 13 notices and source records for Kujo and its seven separately bundled libraries. The packager checked their source binary hashes and the desktop fixture verified the installed notice files using the package manifest. The offline rehearsal denied access to the original notice kit and restored the previous build's encrypted backup from the installed copy. Independent review of the complete static dependency set and redistribution requirements remains open. [Notice verification receipt](../artifacts/dependency-notices-verification.json)

The locked Intel Kujo build graph contains 422 normal dependencies and 64 build or procedural-macro inputs. The inventory records each package's declared license and source. RustSec reported one advisory in the published release lockfile, and the affected package appears in the normal dependency graph. [Declared dependency inventory](../artifacts/kujo-runtime-dependencies-intel.csv), [runtime audit](../artifacts/kujo-runtime-dependency-verification.json), [release gates](release-gates.md)

## Measurements

The [benchmark receipt](../artifacts/intel-benchmark.json) records a cold CLI process per operation on macOS 26.6.2, Intel Core i7-9750H, 16 GiB RAM, and an 8 MiB synthetic binary. Startup, unlock, and search use medians of five calls. Import, verify, backup and restore are individual samples. Timings include process launch, Argon2id where applicable, file I/O, and synchronization. Reproduce with `python3 scripts/benchmark.py`. The initial receipt covers short CLI operations.

A follow-up Intel macOS run measured 48 synthetic text records and a streamed 32 MiB original on local APFS. Across seven cold calls per operation, p95 startup, unlock, and search took 149 ms, 263 ms, and 285 ms. Streamed import reached 54.7 MiB/s, backup 14.3 MiB/s, and restore 11.6 MiB/s. Lexical rebuild processed 146.3 text records/s. The operating system reported 67.4 MiB peak child RSS and aggregate child CPU time equal to 77.0% of one core over the run. Twenty repeated restored reads and five integrity checks passed. The receipt records the command, observed values, and provisional regression thresholds for this synthetic workload. These measurements cover neither isolated encryption nor browser graph rendering. The short repeated-read run leaves sustained session stability unverified. [Resource benchmark](../artifacts/resource-benchmark-intel.json)

Headless Chrome opened a 32-entry graph in 421 ms and loaded later pages at 260 ms p95 across seven trials. A separate native benchmark sealed a 64 MiB original at 48.8 MiB/s and verified it at 107.6 MiB/s. It includes hashing, file I/O, and synced output and excludes vault setup and credential derivation. One local listener served 394 search, graph, and protection-status cycles over ten minutes while the host also ran regression tests. All 39 evidence verifications passed, and sampled listener-tree RSS rose from 27.5 MiB to 29.5 MiB. [Graph, stream, and listener measurements](../artifacts/graph-stream-listener-performance.json)

Four readers and one periodic writer completed 5,525 operations in 15 minutes on a synthetic 512-document corpus. Exact and full-text search p95 were 1.23 s and 1.51 s. Lineage p95 was 1.30 s and import p95 was 1.62 s. Sampled listener and runtime RSS rose from 60.9 MiB to 89.7 MiB and peaked at 153.3 MiB. The final check authenticated 541 originals and 65 ledger entries. The run met all nine development targets.

The stress harness retried sooner than the API’s advertised one-second backoff. The listener refused 3,469 attempts while busy and rate-limited 5,716 more. Reported latencies include admission retries and backoff. Compare with clients that honor `Retry-After` before using these measurements to set concurrency guidance. Production-sized corpora and longer sessions need separate tests. [Concurrent listener benchmark and verification](../artifacts/listener-load-verification.json)

With clients honoring the one-second `Retry-After` header, four readers and one writer completed 684 operations over 181 seconds on a 768-document synthetic corpus. Exact and full-text search p95 rose to 4.49 and 5.67 seconds. The listener returned 406 busy responses, and the harness observed zero rate-limit responses. The final vault check authenticated 779 originals and 63 ledger entries. The earlier latency targets were missed under this workload. A controlled comparison needs a fixed corpus, host load, and run length to isolate the effect of client backoff. [Larger-corpus benchmark](../artifacts/listener-load-verification.json)

A fixed-corpus follow-up compared one reader with four, each alongside one writer. At four readers, exact and full-text search took 5.52 and 5.64 seconds p95 end to end. The successful HTTP attempts took 210 and 376 ms p95. Time before those attempts, including refused requests and backoff, reached 5.33 and 5.31 seconds p95. The listener returned 172 busy responses with four readers and two with one reader. Each run verified 773 originals and 57 ledger entries. Admission retries account for most of the measured search delay in the four-reader run. [Admission timing receipt](../artifacts/listener-load-verification.json)

The listener now allows one operation to wait for up to 400 ms while it executes another. Reserving the wait slot before taking the operation gate prevents a later arrival from taking an available gate ahead of that waiter. Protection status and emergency lockdown continue to bypass both locks. On the same 768-record, four-reader workload, exact and full-text search p95 fell to 1.27 and 1.38 seconds, both below the provisional 2.5-second target. Throughput rose from 3.76 to 5.99 operations per second and busy responses fell from 172 to 77. The 75-second recheck verified 773 originals and 57 ledger entries. [Bounded admission benchmark](../artifacts/listener-load-verification.json)

The 15-minute follow-up completed 3,907 operations and verified 820 originals and 104 ledger entries. Six of the nine provisional targets passed. Exact search, full-text search, and lineage graph p95 reached 2.56, 2.85, and 2.82 seconds, each above the 2.5-second target. The test used four readers and a periodic writer on the 768-document synthetic corpus while other local verification ran. Sustained tail latency and production capacity remain open. [Sustained listener receipt](../artifacts/listener-load-verification.json)

A separate three-minute comparison tested a wider, bounded admission queue on the same 768-document workload. Busy responses fell from 275 to 91, and import p95 fell from 4.65 to 2.61 seconds. The prototype still missed the targets for throughput and p95 exact search, full-text search, and lineage graph. It remains outside the release build. Both runs authenticated 779 originals and 63 ledger entries. [Queue comparison receipt](../artifacts/listener-load-verification.json)

A three-minute listener comparison on the 768-document workload tested retaining only the search ranks needed for the page. Exact, full-text and graph p95 fell from 3.04, 3.09 and 3.14 seconds to 2.68, 2.35 and 2.75 seconds. Full-text search met its 2.5-second target. Throughput rose from 3.68 to 3.83 operations per second, below its target of four. Import p95 rose from 1.49 to 3.17 seconds across ten samples per run. Both runs authenticated 779 originals and 63 ledger entries. The candidate remains on its experiment branch. [Pagination comparison receipt](../artifacts/listener-load-verification.json)

A separate instrumented three-minute run on the same synthetic workload recorded 268 busy responses. Exact search, full-text search and graph took 2.45, 3.43 and 3.21 seconds p95 end to end. The successful requests spent 309, 386 and 324 ms p95 waiting for admission, and 337, 563 and 327 ms p95 executing under the gate. Time before the successful attempt reached 2.06, 2.57 and 2.57 seconds p95. These are independently calculated percentiles. The run authenticated 779 originals and 63 ledger entries. [Instrumented listener receipt](../artifacts/listener-load-verification.json)

Graph ordering probes preserved complete lineage responses and page cursors across sparse and dense fixtures. Callback sorting and decorated string keys were slower on the 768-record fixture. Flattening sorted groups had mixed results at 3,072 records, where sparse graph median rose from 86.3 to 92.1 ms and dense median fell from 67.4 to 61.5 ms. The release keeps the existing graph ordering. [Graph comparison receipt](../artifacts/graph-stream-listener-performance.json)

## Diagnostics and support

The workstation and CLI expose authenticated resource, workflow, policy, storage, and backup status. Explicit checks record scoped index and evidence health and authenticate the vault ledger. The optional CLI provider probe reports the approved models present on local Ollama without including vault data in its request. The support response keeps only fixed labels and check states. Tests cover tamper detection, scope isolation, interactive limits, authorization, and offline invalidation. [Diagnostics and recovery procedures](diagnostics.md), [verification receipt](../artifacts/graph-diagnostics-verification.json)

## Worker and observability verification

The native model and research paths share an installation-level worker pool. The synthetic provider test runs two authorized vault requests concurrently, admits one waiting request, verifies refusal when the queue is full, and tests wait timeouts and offline cancellation. Separate tests confirm that refusal leaves Analyst consent and public research scheduling intact. Diagnostics exposes aggregate occupancy without payloads. A Watchdog receiver accepted one authenticated content-free batch and deduplicated its replay. Lens ran its locked-page checks and authenticated diagnostics flows on desktop and mobile. [Worker controls and verification commands](diagnostics.md), [verification receipt](../artifacts/worker-observability-verification.json)

## Process termination at publication

The Intel macOS APFS test terminates both Citadel processes immediately before and after the catalog rename for imports and compartment key rotations, the backup and restore directory rename, and the original export publication call. Each case verifies the reopened state through the ordinary CLI. Before catalog publication, the previous evidence remains readable and verification reports the unused ciphertext. After rotation publication, the original ID and digest remain stable and retirement resumes from the authenticated catalog. A backup or restore staged before publication can resume. A published destination verifies and rejects replacement.

The earlier link-based export could leave two names for the same plaintext after the destination became visible. Exclusive rename removes the staging name at publication. A kill before publication can still leave a private plaintext staging file. The authorization remains consumed on either side, and the ledger may lack a completion event. The matrix passed on APFS and a disposable HFS+ RAM disk. Power loss, kernel panic, and other filesystems remain separate verification work. [Crash matrix](../scripts/verify-crash-boundaries.py), [observed results](../artifacts/publication-crash-verification.json)

The lockdown fixture kills the command before or after publication of `protection.json` while a separate loopback listener remains live. Before publication, the previous state and listener authorization remain usable. After publication, the vault is locked and the existing listener bearer is revoked. Both cases preserve offline mode. Retrying a pre-publication interruption completes lockdown, and a fresh vault unlock in either case preserves the original and leaves the prior export approval and listener bearer revoked. The focused cases passed on both APFS and HFS+. [Crash matrix](../scripts/verify-crash-boundaries.py), [observed results](../artifacts/publication-crash-verification.json)

The restore fixture introduces synthetic corruption after the staged catalog has been written. Citadel rejects the damaged catalog before publishing the destination. A retry with the same authenticated staging plan and source restores and verifies the original. [Crash matrix](../scripts/verify-crash-boundaries.py), [observed results](../artifacts/publication-crash-verification.json)

## Verification coverage and limits

| Requested surface | Executed evidence in the development build | Remaining verification |
|---|---|---|
| Domain, schema, classification, search, and intelligence | VM fixtures exercise classification and expiry, catalog validation, indexing parity and integrity, Analyst source selection, and research revisions. CLI fixtures check typed records, claim conflict and source reuse, scope, lineage, graph, timeline, reports, and retention. [VM fixtures](../tests/policy_test.kujo), [CLI integration](../tests/integration.py) | Extraction quality, entity disambiguation, and model-dependent retrieval require broader evaluation datasets. |
| Cryptographic binding and lifecycle | The native test exercises the published Ed25519 known answer through Citadel's checkpoint adapter and rejects a changed message, signature-key mismatch, wrong evidence context, wrong encryption key, and changed ciphertext. Identical inputs produced distinct stream headers. CLI tests exercise recovery credentials, key rotation and retirement, rollback anchors, Courier signatures, corrupt data, and backup restoration. [RFC 8032 Test 2](https://www.rfc-editor.org/rfc/rfc8032.html#section-7.1), [native fixture](../tests/native_crypto.c), [rotation evidence](../artifacts/rotation-verification.json) | Independent format, nonce lifecycle, and key-management review remain release gates. |
| Isolation and Firewall | Synthetic tests verify cross-scope rejection at retrieval, browser previews, reports, workflows, CLI, API, and exports. They exercise consent bound to payload, destination, timing, policy changes, scoped model data, and safe research networking. The privacy probe checks disk canaries and the Lens runner scans generated text artifacts for its synthetic credentials. [Local API](../artifacts/local-api-verification.json), [privacy evidence](../artifacts/security-privacy-verification.json) | Cross-platform caches, broader adversarial inputs and independent isolation review remain open. |
| Document ingestion | Synthetic fixtures exercise supported text, raster, Office and PDF paths, size and archive bounds, malformed and inert content, guarded external references, and optional English OCR. [Office and file tests](../artifacts/document-verification.json), [examination evidence](../artifacts/document-examination-verification.json) | Broader parser crash coverage, unsupported PDF fonts, OCR languages and corpus accuracy remain open. |
| Durability and resources | Recovery fixtures exercise interrupted staging, verified restart paths, concurrent operations and failure preservation. The 16 MiB disposable disk test rejects an import when less storage is available than the input, then verifies prior data and successfully retries. Four readers and one writer completed a 15-minute synthetic listener workload. [Recovery evidence](../artifacts/recovery-verification.json), [concurrent listener evidence](../artifacts/listener-load-verification.json), [disk-pressure check](../scripts/verify-disk-pressure.py) | Storage power-loss behavior, further interruption boundaries, sustained memory pressure, and production soak coverage remain open. |
| Interfaces and accessibility | Real Chromium covers scoped navigation, lock cleanup, import and search, dossiers, graph and timeline, preview, preferences, approvals and diagnostics. Lens adds automated desktop and mobile checks. [Workstation fixtures](../tests/workstation.py), [observability verification](../scripts/verify-observability.py) | Broader accessibility and assistive technology testing and full UI coverage of mission and Analyst workflows remain open. |

## Workstation accessibility verification

The Chrome keyboard fixture uses a 320-pixel viewport with reduced motion. It exercises unlock and error announcements, visible workspace focus, mobile navigation and Escape, search results, scrolling extracted text, a named modal with feedback and focus return, Analyst source counts, and protected context removal on lock. Chromium's accessibility tree exposes the editor as a named modal and the test checks live status text. The checks cover the browser's semantics and actual key input. [Keyboard fixture](../tests/workstation.py), [modal dialog guidance](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/), [status message guidance](https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html)

The same workstation keyboard fixture passed in Playwright WebKit 18.2 on Intel macOS using Option+Tab to advance through controls. It checked accessible roles, modal state, live status text, and focus behavior. Run it with `python3 -m playwright install webkit` and `CITADEL_WEBKIT_TEST=1 python3 tests/workstation.py WorkstationTests.test_webkit_keyboard_task_flow`. [WebKit verification receipt](../artifacts/webkit-workstation-verification.json), [Apple keyboard navigation](https://support.apple.com/guide/safari/keyboard-shortcuts-and-gestures-cpsh003/mac), [Playwright WebKit](https://playwright.dev/python/docs/browsers#webkit)

The Recovery keyboard fixture passed in Chrome and Playwright WebKit at the same 320-pixel viewport. It checks focus at review, after discard, and after backup creation, verification, and rehearsal. It verifies that discarding a review leaves backup storage untouched, rehearsing requires confirmation, and locking by keyboard clears the result from the view. Run the WebKit case with `CITADEL_WEBKIT_TEST=1 python3 tests/workstation.py WorkstationTests.test_webkit_creates_verifies_and_rehearses_managed_backup`. [Cross-engine verification receipt](../artifacts/webkit-workstation-verification.json)

The axe-core scan uses desktop and 320-pixel viewports on six synthetic states, including Recovery review and its backup receipt. The receipt records passed checks, violations, and targets flagged for manual review. Desktop contrast review targets included decorative navigation glyphs and sidebar labels. Safari and embedded WKWebView keyboard coverage, VoiceOver, and full accessibility conformance remain unverified. [Accessibility receipt](../artifacts/workstation-accessibility-verification.json)

The Intel candidate at `e48e10c` passed the Chromium keyboard and accessibility-tree fixture. Axe-core found zero automated violations across the 12 viewport and state combinations. A follow-up measured all 90 flagged targets across four desktop states using Chromium's computed foreground and background colors. The lowest ratio was 8.32:1 against the 4.5:1 normal-text threshold. This measurement covers the flagged labels, control text, and decorative glyphs. [Current Chromium receipt](../artifacts/workstation-accessibility-verification.json), [WCAG contrast criterion](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)

## Deterministic evaluation gate

On December 1, 2026, the archived Intel candidate at `2320d63` built without process networking and passed all 37 deterministic checks in one release-stage run. The run used the checksum-verified Caddy TLS gateway. A separate offline installation rehearsal consumed the same archived source, verified the noticed bundle, and restored an original and its ledger through the installed CLI. [Intel candidate verification](../artifacts/intel-development-candidate-verification.json)

The later Intel candidate at `9474a50` passed all 37 deterministic cases in one run with strict command and path policies enabled. All eight Eval artifacts verified. The suite exercised plain loopback Relay delivery. A separate run verified certificate identity, sealed delivery, and route revocation through checksum-verified Caddy 2.11.9 over TLS 1.3. Live model relevance and abstention remain open. [Current Eval receipt](../artifacts/release-eval-policy-verification.json)

The citation review candidate at `dd7830c` passed 36 release cases, including Chromium citation review and the Relay fixture with the loopback TLS gateway configured. The slow-provider case exceeded its 55-second Eval budget twice. Its unchanged assertions passed in a direct run in 70.1 seconds. Increasing the Eval budget to 100 seconds let the same case pass under release policy. All 37 cases now have passing evidence across the two suite definitions, which differ only in that execution budget. [Citation review release receipt](../artifacts/release-eval-policy-verification.json)

The Intel candidate at `43bb71c` has passing evidence for all 38 deterministic cases under release policy across the full run and eight focused Chromium rechecks. The full run was inconclusive with 30 passes, seven missing browser completion markers, and one browser timeout. All eight passed when selected individually with the same suite definition and command policy. The full run also verified Relay over the loopback TLS gateway and the slow-provider case. Passing marker cases had zero command exit status. The receipts preserve both outcomes. [Scripted demo candidate verification](../artifacts/release-eval-policy-verification.json)

The workstation fixture runner now records unittest results on the stream Eval retains. It publishes completion markers only after successful cleanup. With Chrome checks disabled, a focused release run failed as intended and preserved the skip reason. Separate focused runs passed the scripted citation, reviewed Analyst request, and seeded backup. [Workstation fixture receipts](../artifacts/release-eval-policy-verification.json)

The archived Intel checkout at `ab939f9` ran all 40 intelligence cases under strict release policy. The full run was inconclusive with 38 passes. The annotated quality case timed out and then passed in isolation. The Chromium document-examination check remained open after missing transient GIF frames and encountering setup failures on rechecks. The full run still verified the exact PDF citation path, demo backup, and loopback Relay TLS. The two updated Spec files passed strict validation. [Intel release receipts](../artifacts/release-eval-policy-verification.json)

The Chromium fixture now records frame changes inside the browser and uses a checked-in synthetic JPEG. It verified the full animation sequence, final pixels, cancellation, document navigation, and lock cleanup. The corrected fixture passed directly and under strict release policy at `a19d161`, giving passing evidence for all 40 cases across the archived run and targeted rechecks. [Chromium recheck receipt](../artifacts/release-eval-policy-verification.json)

The Intel 1.47.0 intelligence suite has passing evidence for all 54 case IDs across a complete run and a focused Chromium Courier recheck. The first complete run passed 49 cases and recorded a temporary-directory failure. Using a private scratch volume recovered four failures. A fixture change corrected the remaining demo check by comparing stable backup fields and validating age separately. The next complete run passed 53 cases. After the Courier fixture waited for the actual import-review response, its focused release-policy check passed. The six pure VM fixtures and two native scheduled-operation fixtures also passed in their intended runners. [Intel 1.47.0 evidence](../artifacts/release-eval-policy-verification.json)

The pinned Courier, conversation, and keyboard fixtures now wait for their protected API responses before checking the rendered state. All three passed their focused release check. A subsequent complete run passed 51 cases and recorded three other Chromium failures. Further rechecks could not complete after Eval ran out of space writing its output. Chromium then reported a startup storage error even with fixtures and Eval artifacts on the scratch volume. [Readiness and storage evidence](../artifacts/release-eval-policy-verification.json)

After Chromium could launch again, all three remaining cases passed a focused release run from the same runtime and test code. The case IDs match the earlier failures. All 54 therefore have passing evidence across the complete run and the focused recheck. [Focused recovery evidence](../artifacts/release-eval-policy-verification.json)

Candidate `e5c4330` passed all 57 deterministic intelligence cases in one Intel macOS release-policy run with Chromium enabled and Relay on loopback. All eight Eval artifacts verified. The earlier run stopped in three Chromium startup checks. On macOS, use separate private directories on writable scratch storage for `TMPDIR`, `MAC_CHROMIUM_TMPDIR`, and the Eval output. Chromium uses `MAC_CHROMIUM_TMPDIR` for its own temporary socket directory. [Intel 1.50.0 receipt](../artifacts/release-eval-policy-verification.json), [Chromium temporary directory implementation](https://chromium.googlesource.com/chromium/src/+/refs/tags/146.0.7680.180/base/files/file_util_apple.mm)

The Intel offline installation gate builds an archived candidate and an archived prior commit under process network denial. It installs the candidate bundle under a fresh synthetic home and restores a prior encrypted vault using the bundled runtime. The fixture also denies the installed process access to the source trees and Homebrew roots, rejects a changed bundle file, and verifies refusal to replace the restored vault. This is a same-host headless rehearsal. [Offline installation verification](../artifacts/offline-install-verification.json)

Candidate `27660b5` passed all 58 intelligence cases under the 1.51.0 release policy on Intel macOS with Chromium enabled. All eight Eval artifact digests verified. The run included scoped local redaction corroboration and loopback Relay. [Intel 1.51.0 receipt](../artifacts/release-eval-policy-verification.json)

Integrated candidate `8e17656` passed all 58 deterministic intelligence cases in one 1.53.0 release-stage run on Intel macOS with Chromium enabled. A separate manifest check verified all eight Eval artifacts. The suite used synthetic vaults and loopback Relay. [Intel 1.53.0 receipt](../artifacts/release-eval-policy-verification.json)

Build Citadel and install Python Playwright and Chrome before running the release-stage suite. From the Citadel root, supply the Kujo Eval entry file and use isolated imports so the two projects can resolve modules with the same names.

For the optional TLS gateway check, set `CITADEL_MAILBOX_TEST_CADDY` to the absolute path to Caddy 2.11.9 and put OpenSSL on `PATH`. The mailbox fixture uses the gateway when that variable is set. It verifies plain loopback delivery by default.

```sh
eval_entry=/absolute/path/to/eval/main.kujo
CITADEL_BROWSER_TEST=1 kujo run --isolated-imports "$eval_entry" run evals/intelligence.json --policy-stage release --output-dir .state/citadel-eval --json
kujo run --isolated-imports "$eval_entry" verify-manifest --output-dir .state/citadel-eval --json
```

The release overlay admits only the checked-in fixture commands and named project paths. The worker and Chromium cases require observed completion markers, so skipped fixtures fail their cases. The suite runs without a live model. The annotated fixture measures text and candidate extraction, scoped retrieval, citations, and report grounding. Live Ollama scores are recorded separately. [Eval suite](../evals/intelligence.json), [intelligence evaluation](intelligence-evaluation.md)

## PDF text extraction and page previews

The macOS worker extracts bounded text from eligible PDFs and ties search hits to original page numbers. Synthetic checks preserved the encrypted original on malformed, oversized, and over-page-limit inputs, verified blank page handling, and observed no connection to a loopback URI embedded in a PDF action. The packaged application also extracted a synthetic PDF via its selected-file operation. A Base-14 Helvetica fixture returned text with declared font metrics and no text when those metrics were removed. [PDF text verification](../artifacts/pdf-extraction-verification.json)

The worker rasterizes page content within the same process limits. It preserves page orientation and attempts a 304-pixel fallback if a 576-pixel preview exceeds the 300 KiB response limit. A synthetic embedded font rendered successfully. Some unembedded fonts can disappear from the preview under the worker's font restrictions. Interactive elements and annotations are outside the page-content preview. Broader font compatibility remains open. [PDF page preview verification](../artifacts/pdf-preview-verification.json)

## Optional optical character recognition

The optional Intel macOS OCR worker uses a locally installed and embedded Tesseract English model. It reads documents after entering the same pure-computation sandbox used for document parsing. Optional OCR applies to operator-selected PDFs, PNGs and JPEGs. A mixed PDF keeps its native text and attaches recognized text to the physical pages without native extraction. Search results carry the part method and original digest. The standard build can record OCR as unavailable while retaining the original. Multilingual recognition, handwriting, page layout evaluation and measurements across a representative corpus remain open. [Optional OCR verification](../artifacts/ocr-verification.json)

The Intel OCR bundle includes notices for Kujo, all 17 bundled libraries, and the embedded English model. The packager checks the model bytes in the worker before publication. The packaged worker recognized synthetic calibration text and loaded the reviewed libarchive and liblzma from the app. [OCR bundle dependency and notice receipt](../artifacts/ocr-notices-verification.json)

The checkout OCR build now stages its own dependency directory using the same relocation and version checks. The fixture observed all 16 third-party libraries loading from that directory while the worker recognized the calibration text. A rebuild with older libsodium failed and left the active worker in place. The source dependency changes also preserved the noticed desktop package. [Checkout OCR verification](../artifacts/checkout-ocr-dependency-verification.json)

Build the optional worker and `.build/Citadel-OCR.app` using the [installation guide](installation.md#optional-local-ocr). Run the source, Chromium, and package checks with the same Eval entry as above.

```sh
CITADEL_OCR_TEST=1 CITADEL_BROWSER_TEST=1 kujo run --isolated-imports "$eval_entry" run evals/ocr.json --policy-stage release --output-dir .state/citadel-ocr-eval --json
kujo run --isolated-imports "$eval_entry" verify-manifest --output-dir .state/citadel-ocr-eval --json
```

## macOS desktop development gate

The AppKit and WebKit bundle contains the pinned runtime, relocated native dependencies, and the existing workstation. The separate Eval case checks the packaged manifest, synthetic Office, PDF, email, media, saved web pages, structured datasets, Markdown and source code, batch and ZIP intake, packaged PDF page rendering, WebKit access to the packaged listener, and socket closure after both the native quit path and abrupt loss of the supervising process. Run the case after building the bundle as documented in the [installation guide](installation.md). [Desktop Eval suite](../evals/desktop.json), [desktop evidence](../artifacts/desktop-package-verification.json), [XML and YAML package evidence](../artifacts/xml-yaml-verification.json)

A fresh standard Intel development bundle passed the desktop 1.17.0 release Eval and the separate smoke with simulated sleep, screen lock, and session deactivation. The smoke matched all 78 packaged file digests and verified the packaged launcher, document previews, redaction, Analyst citations, demo backup, and listener shutdown. This run used the unsigned standard package without the optional OCR worker or notice kit. [Desktop verification receipt](../artifacts/desktop-package-verification.json)

## Unmet production gates

- Obtain independent review of cryptographic formats, key custody, session and API boundaries, crash residue, backup behavior, dependency integrity, and model egress. Establish operational custody for external checkpoints and independently governed checkpoint and Courier identity rollover.
- Implement platform credential stores, hardware-backed keys, and encrypted device synchronization.
- Verify isolation and resource use on larger corpora and longer mixed workloads. Workflows that run unattended require an explicit credential custody design.
- Expand sandboxed parsing, OCR and redaction coverage. Remote Analyst transport requires policy-mediated egress and destination verification.
- Validate source independence, uncertainty handling, workflow lifecycle, model relevance and abstention, and visualization accessibility on representative sources and tasks.
- Sign, notarize, and verify the Intel AppKit and WebKit bundle on a clean offline host. Apple Silicon, Linux, and Windows each require their own implementation or verification. [Platform compatibility](compatibility.md), [release acceptance gates](release-gates.md)

## Implementation composition

The implementation report records the measured Kujo, native adapter, desktop, browser, and launcher source and describes the runtime boundaries. [Measured application source](implementation-report.md#measured-application-source)
