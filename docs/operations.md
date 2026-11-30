# Operator reference

## CLI and workstation

`./citadel help` lists direct commands. Remote clients are outside this interface. For the full CLI use `./citadel request` with a single JSON object on stdin, then close stdin. For protected commands supply `operation`, `vault` and `passphrase`, plus `compartment` for scoped operations. API and CLI return JSON operation results. Keep requests containing secrets away from shell history, arguments, environment variables, and saved logs. Direct CLI commands carry vault IDs, labels, paths, and search arguments in the OS process list. Use a protected stdin producer when those values are sensitive.

The [CLI reference](cli.md) covers named commands, protected stdin, explicit output modes, confirmations, and exit status.

The optional listener is `127.0.0.1:8787` by default. `POST /api/v1/operations` accepts bounded JSON with exact `Content-Type: application/json` and `Authorization: Bearer TOKEN`. Requests with an Origin must use the workstation origin. The Host must match the selected loopback authority. The token is generated for that listener and expires after eight hours. Protected operations also require the vault passphrase. The listener serves no CORS permission, marks responses `no-store`, and permits one active state operation per server. Malicious local processes and browser extensions with equivalent OS access remain outside the boundary.

The [Local API v1 reference](local-api.md) covers capability discovery, stable errors, rate limits, and compartment activity replay.

Browser operations cover vault creation and access, compartment creation and lock state, record creation and inspection, search, pasted text and selected-file import, source-part inspection, graph and timeline lists, retrieval, activity, and evidence verification. Backup, restoration, Courier, import by filesystem path, original export, signed checkpoints, and provider transport use explicit CLI operations.

### Command Center

The command center opens after vault unlock. Selecting a compartment updates its classification, indexed context, pending approvals, jobs due, and original-byte usage. Its cards and recent activity contain data only from the selected compartment. Documents, Evidence, and the record inspector use the existing protected records. The inspector also shows versioned provenance and revision metadata.

Use Vaults to switch credentials and Compartments to select or lock a scope. The Firewall lists current review IDs and expiry times. Automation shows the configured workflows and their recorded status. Analyst offers local source lookup and shows policy for the model connection. Provider execution and automation changes still use their approved CLI workflows. Courier displays the vault’s public exchange identity. Recovery displays the configured recovery state.

Settings applies compact or comfortable spacing and supports system or reduced motion. Only these display preferences persist in browser storage. Use the skip link or keyboard-activated navigation to move focus into the workspace. At narrow widths, Modules opens navigation. Press Escape in the menu to close it and return to Modules. Search and Analyst source lookup announce counts without moving focus away from the query. When examining a long document, tab to Extracted document text and use Page Up or Page Down. Locking clears the protected panels and status text. Lock down vault is available from the top bar.

Each compartment starts with the Operations workspace. The layout picker also offers Research, Analyst, Intelligence Board, Vault Management, Security, Mission Control, and Minimal. Use **Edit layout** to show or hide panels, reorder them, set half or full widths, and save a named layout. Both widths use the full available column on small screens. Each compartment can save eight layouts. **Restore default layout** selects Operations. Saved layouts remain available in the picker until deleted. Active and named layouts are stored in the encrypted vault for the selected compartment. If another client changes the layout while you edit it, reopen the command center to load the latest revision.

The Analyst and Research workspaces compare up to six recent documents in the selected compartment. Evidence receipts link to records where you can verify the original bytes. Vault Management shows the last recorded completed backup. Use `backup-health` with the backup location to check the current media.

### Visualizations and intelligence boards

Open Graph or Timeline and choose a dataset. Each panel names the source of its data and shows how it is measured. Filter the loaded data by text. Use Zoom to enlarge a relationship drawing or Entries shown to change the size of a chart or timeline window. The list beneath a drawing offers keyboard access to the same records and links. Distribution bars offer sample records. The views send up to 120 entries per dataset. Coverage counts and confidence labels come from stored records. Corroboration groups originals by digest, and source independence remains unverified.

Use **Import text version** or **Import file version** from a document in the inspector. Each import preserves a new original and references the old version in the same compartment. It inherits the higher of the predecessor's classification and the classification for the new import. Open **Version comparison** under Graph to review an earlier and later version side by side.

Open **Intelligence Board** to create and save a board in the selected compartment. Choose a card type and a source record. Enter a record ID directly for sources missing from the picker. Drag card labels to reposition them, or focus a label and use the arrow keys. Hold Shift to move in larger increments. Draw a manual connection by choosing two cards and a label. The board draws evidence citations from stored record references and can verify the cited original bytes on request. Verification applies to the original's integrity. Source titles and records remain accessible through the regular inspector.

### Document examination

Open a document to inspect extracted text and its individual source parts. Metadata includes source and acquisition, classification, and the original and derived digests. Processing shows the authenticated receipt and each recorded part's digest and character range. Related records separate cited evidence and linked records from verbatim entity and claim candidates. Candidate extraction uses explicit labels and local text patterns. Treat candidates as source text awaiting review.

Annotations are compartment notes attached to one immutable document version. Select a passage in **Annotations** and choose **Use selected text**, or annotate the whole document. The server derives the passage and digest from the selected character range. Use **Versions** to compare a version family, or **Compare** to enter another document's record ID. Comparisons report added and removed text lines, metadata changes, extracted and linked claims, and cell or field changes for CSV, TSV, JSON, and XLSX. Text and structured comparisons show bounded sections.

PNG previews are available on request in the document inspector and on saved image cards. The service verifies the original digest before returning the bytes. The browser draws PNGs up to 2,048 pixels per side and 128 KiB in memory. Extracted text is displayed literally. Preview data is cleared from the interface on lock and excluded from browser storage and HTTP caches.

### Intelligence reporting

Open **Dossiers** and select a report template and a reporting period of 1 to 90 days. Reports cite up to 12 records from the selected compartment. Counts and classifications account for all qualifying records in the period. The Activity Ledger and Vault Integrity templates authenticate the vault ledger and report scoped data. Evidence and integrity reports verify sampled originals within a 16 MiB budget. Corroboration groups identical original digests. Confidence labels come from stored records and remain distinct from integrity and source independence.

New reports and revisions start in Draft. Move a revision through In Review to Approved or Changes Requested. Review decisions are recorded against the immutable version. Creating a revision preserves the previous record and its review history.

Choose a daily or weekly repeat interval and authorize the schedule. The existing foreground `automation-watch` command runs due schedules with vault credentials. You can also use the confirmed `automation-run` operation. Each run creates a fresh draft in the same compartment.

To attach AI-selected excerpts, use the existing approved Analyst CLI workflow. Supply the same optional `report_draft_title` in the proposal and approval. A successful selection saves an evidence note. Attach the note by ID using `draft` or select it in the Dossiers report form. Generated reports remain deterministic.

Use `report-export-propose` with the approved report ID, a format of `markdown`, `json`, `csv`, or `html`, and destination `local-stdout`. Verify the preview and use `report-export-approve` with its ID, SHA-256, format, and destination. Local export follows the existing classification policy. The authorization binds the current review and can be used once. Use the existing encrypted Courier operations for packages. A Courier evidence bundle must select all records it references and remain within the bundle's size and record limits.

| Operations | Arguments beyond the common fields |
|---|---|
| `vault-create`, `vault-list`, `vault-info`, `vault-rename`, `vault-archive`, `vault-unarchive` | `name` on create or rename. List returns opaque IDs. |
| `vault-lockdown`, `vault-unlock`, `protection-status` | Lockdown requires `confirmed: true` and the selected vault credential in the API. Unlock requires the vault credential. Status needs only the listener bearer in the API. |
| `compartment-create`, `compartments`, `compartment-lock`, `compartment-unlock`, `compartment-policy` | `name` and minimum numeric `classification` on creation. Policy accepts classification increases and `model_enabled` for Public scopes. |
| `workstation-overview`, `dashboard-save` | Request `include_dashboard: true` to load layouts and panel data. Mutations take `expected_revision` and `action` of `activate`, `save`, or `delete`. Save accepts `name`, ordered `panels` with `id` and `width`, and optional saved-layout `id`. Activate and delete take `id`. |
| `reports`, `report-create`, `report-review`, `report-schedule` | Listing returns template and report IDs. Manual creation takes `type` plus optional `days`, `title`, `to_ms`, `classification`, `previous`, and `draft`. Review requires `id`, `state`, `expected_revision`, and `confirmed: true`. Schedule takes automation timing and a template `input` with `type`, optional `days` and `title`. |
| `report-export-propose`, `report-export-approve` | Use the CLI. Propose with report `id`, `format`, and `destination`. Approve with returned authorization `id`, exact `sha256`, `format`, and `destination`. |
| `import-file`, `import-text`, `evidence-verify` | `title`, `source` (absolute path or text), optional `classification`, `tags`, and `previous_revision` for importing a new document version. Verification accepts `id`. |
| `import-selected-file` | `title`, `filename` (basename), `source` (standard base64 of up to 256 KiB), optional `classification`, `tags`, and `previous_revision`. The listener receives file bytes from the workstation picker or drop target. |
| `records`, `inspect`, `record-add`, `record-revise` | Optional `kind`, `offset`, `limit` on listings. Add uses `kind`, `title`, `body`, `refs`, `details`, and classification. Revise takes `id` and changed fields. |
| `inspect` with `include_examination: true`, `document-preview`, `document-annotate` | All take a document `id`. Annotation requires `title` and `body`, plus optional zero-based Unicode character offsets `start` and exclusive `end`. PNG preview is limited to 128 KiB. |
| `search` | `mode`, `query` or Boolean term arrays, optional filters, and `offset` / `limit`. |
| `index-verify`, `index-rebuild`, `index-drop` | Check or maintain the encrypted lexical index in the selected compartment. Rebuild and drop require `confirmed: true` and use the CLI. |
| `graph`, `timeline`, `claim-assess`, `mission-brief` | Claims and hypotheses accept document IDs in `details.support` and `details.contradiction`. Assessment takes `id`. Mission briefing takes mission `id` and a dossier `title`. |
| `visualization` | Requires a `dataset`. Network and claim evidence datasets accept an optional `record` ID from the same compartment. |
| `boards`, `board-read`, `board-save`, `board-verify-link` | Board reads take `id`. Save accepts `action` of `save` or `delete` and `expected_revision`. Saving also takes `name`, positioned `cards`, and manual `links`. Evidence-link verification takes board `id` and the `from` and `to` card IDs. |
| `verify`, `activity`, `ledger-checkpoint`, `ledger-checkpoint-verify` | Signed verification supplies `checkpoint` and `trusted_public_key`. The standalone checkpoint verifier requires those fields and uses no vault credential. |
| `activity-feed` | Requires a compartment. Page with an `after` cursor and `limit` of 1 to 64. Use `tail: true` for the latest page. |
| `backup-create`, `backup-verify`, `backup-health`, `backup-restore`, `backup-rehearse` | Use private absolute source or destination parent directories. Restore publishes into `CITADEL_HOME`. Rehearsal takes a separate `destination`. JSON requests can specify `resume`, `max_bytes`, health thresholds, and recovery credentials. |
| `storage-status`, `storage-validate`, `storage-quota`, `storage-compact` | Vault-level CLI operations. Quota configuration takes `limits`. Quota changes and compaction require `confirmed: true`. |
| `storage-retention`, `storage-delete-plan`, `storage-delete` | Scoped CLI operations. Retention takes `age_ms` and `confirmed: true`. Review uses selected `ids` or `mode: "retention"`. Deletion requires the exact reviewed fields and confirmation. |
| `model-schema`, `model-read`, `model-list` | The schema is public. Read and list require vault credentials, a type, and a selected compartment where applicable. [Information model](information-model.md) |
| `rewrap`, `recovery-enable`, `recovery-disable`, `recovery-reset` | Use `new_passphrase` for rewrap and reset. Recovery operations require `confirmed: true`. Reset uses `recovery_token` instead of the vault passphrase. |
| `compartment-rotate-key`, `compartment-retire-ciphertext` | Scope to a compartment and supply `confirmed: true`. Rotation preserves IDs and content digests, invalidates prior approvals, and reports any pending ciphertext retirement. |
| `vault-rotate-key`, `vault-retire-ciphertext` | Supply `confirmed: true`. Vault rotation also requires a distinct `new_passphrase` and `confirmed_retire_recovery: true` when a recovery token is active. If the response reports pending retirement, retry it with the credentials for the active vault generation. |
| `export-propose`, `export-approve`, `export-original-propose`, `export-original-approve` | Propose by record `id` and destination. Approve with returned ticket `id`, exact `sha256`, and destination. Text uses `local-stdout`. Original bytes require an absent file in a separate private absolute directory. |
| `courier-propose`, `courier-create`, `courier-import` | Passphrase packages use destination `local-stdout`. Create and import use `package_passphrase`. Import receives the returned `package` object. |
| `courier-identity`, `courier-recipient-propose`, `courier-recipient-create`, `courier-recipient-import` | Pin the recipient’s `x25519:…` destination independently. The importer pins `trusted_sender` to the sender’s Ed25519 signing key. The signed sealed-box payload is capped at 96 KiB. |
| `courier-bundle-propose`, `courier-bundle-export`, `courier-bundle-review`, `courier-bundle-import` | CLI only. Propose and export use `selection` and `destination`. Review and import use `package` plus `package_passphrase` or `trusted_sender` as applicable. Confirmed export and import require their exact review fields. |
| `analyst-sources`, `analyst-propose`, `analyst-approve` | Query, optional exact `retrieval_query`, and configured model. Approval requires the matching ticket, digest, destination, and `public_query_confirmed: true`. Use `analyst-request` for approval. |
| `automation-workflows`, `automation-list`, `automation-create`, `automation-set-enabled`, `automation-run`, `automation-tick`, `automation-cancel` | CLI only. Workflows lists the fixed permissions. Create specifies the workflow and schedule. Set-enabled, run, and cancel take an automation `id`. State-changing operations require `confirmed: true`. |
| `terminal-commands`, `terminal-plan`, `terminal-run`, `terminal-receipt-verify` | The first three use the selected compartment. Plan and run accept `action`, `arguments`, and optional `origin`. Run also takes `plan_id`, `plan_sha256`, and `confirmed: true`. Receipt verification is CLI only and takes `receipt`, `trusted_public_key`, and optional `result`. |
| `overwatch-review`, `overwatch-import`, `overwatch-evidence` | Review and import take the untouched packet as `source`, independently reviewed `expected_digest`, and `share_key` for signed packets. Import also requires `authorized: true` and `title`. Evidence lookup takes a finding `id`. |

## Session protection and offline operation

Run `./citadel lockdown VAULT` to lock a selected vault or `./citadel lockdown --all` to lock the data root, including vaults created under that policy. The owner of the local data root can run either command without a vault passphrase. The workstation’s **Lock down vault** button applies the selected-vault policy using the open vault’s credentials.

Both forms revoke every listener bootstrap token and outstanding export, Courier, and analyst approval in that root. The policy persists across restarts. Run `./citadel vault-unlock VAULT` and enter the current passphrase for each vault you want to reopen. Restart the listener to receive a new URL. An admitted operation can complete a local write while lockdown is taking effect. Protected results still pending at the response check are discarded.

The workstation clears its open view and aborts the pending browser request when the operator clicks **Lock**, the configured idle interval expires, or the listener reports revocation. Start the listener with `CITADEL_IDLE_SECONDS` set to 5–3,600 seconds to change the default of 300, or `CITADEL_LOCK_ON_HIDDEN=1` to also lock the view when it becomes hidden. Idle time includes time spent asleep. Window closure discards that page’s session, and the listener URL expires separately. There is no native sleep or OS session-lock integration.

Run `./citadel offline on` to disable analyst and public research connections or `./citadel offline off` to allow new approvals. `./citadel protection-status` reports the effective policy. The local browser listener, encrypted storage, search, deterministic analysis, and local backups remain available while offline. A policy change invalidates existing analyst approvals. Activating offline mode or lockdown terminates an active supervised network worker and discards its response. An independent model service can retain bytes it already received or continue its own computation. [Public research controls](research.md)

For disconnected use, stage the verified Kujo runtime, compiler and native dependencies, this checkout and its local documentation, and any optional local model service with its already installed model data. Compare staged files with the trusted publisher’s digests or signatures on the receiving system. The build uses installed dependencies without fetching them. Keep backups on private, encrypted local storage and rehearse restoration into a separate disconnected root.

## Classification, intelligence and exchange

Levels 0–4 are Public, Internal, Confidential, Restricted, and Citadel. A new record inherits the maximum of its requested level, compartment floor, and referenced records. A floor can be raised in place and invalidates outstanding approvals. Section text and exact search excerpts remain in the encrypted catalog. Each scope is checked before data is returned. No background operations run when Citadel is stopped.

Local text and original-file exports and Courier packages are allowed only for levels 0–1. Approval is bound to the operation, scope, destination, digest, policy version, and expiry. A successful approval consumes the ticket. Original publication and local inference consume the ticket before the external effect. Arbitrary network destinations, APIs, tools, commands or shell programs are outside the available workflow. Local filesystem backup is a full encrypted vault copy. Rehearse restoration in a separate private root.


Notebook entries, entities, claims, events, findings, hypotheses, dossiers, missions, and other supported record kinds keep stable IDs and immutable revisions. Relationships link two existing entities. Timeline requires an explicit calendar date. Claim assessments group exact duplicates by source SHA-256 and surface operator-labeled support and disagreement. Source independence and factual truth require review. Deterministic mission briefing joins bounded verbatim excerpts with original record IDs.

## Local automations

Use `./citadel automation-workflows` to review the built-in workflows and their exact permissions. Use `./citadel request` with a protected stdin producer to create an automation. Alongside vault credentials and the compartment ID, supply `workflow`, `name`, `interval_ms` from one minute to 31 days, and `confirmed: true`. Optional fields are `description`, `enabled` (defaults to false), `start_ms` (defaults to now plus the interval), and `budget_ms` (100–10,000 ms, default 5,000). For `evidence-verify`, supply `input: {"id":"DOCUMENT_ID"}`. For `mission-brief`, supply `input: {"id":"MISSION_ID","title":"Dossier title"}`. The other workflows take empty input.

Supported workflows rebuild or verify the lexical index, verify one document or a compartment’s originals, count exact duplicate documents, and create a mission dossier with references. A document verification is capped at 16 MiB. A compartment verification is capped at 128 originals and 32 MiB in aggregate. The execution deadline is checked between records and before publication. Native verification and encrypted catalog publication may complete an individual step after the deadline.

Run `./citadel automation-tick VAULT COMPARTMENT` to execute at most one due automation. Run `./citadel automation-watch VAULT COMPARTMENT SECONDS` to process due automations in the foreground for up to an hour. It reads the passphrase from the terminal, keeps it in process memory while active, and stops on lockdown or authentication failure. The timetable advances from completion and skips missed intervals. Use a confirmed `automation-run` request to run a specific enabled automation immediately. Local scheduling works while offline.

Run `./citadel automation-list VAULT COMPARTMENT` for the effective enabled state, next execution, and up to 12 recent receipts per automation. Workflows use a fixed permission set, a single compartment, and no network. A committed run stores its receipt and any catalog changes in the same encrypted publication. The response `status` distinguishes completed runs, processing failures, expired budgets, and cancellation. Configuration and committed runs appear in the authenticated ledger.

Use `./citadel automation-cancel VAULT COMPARTMENT ID` to disable the definition and stop a pending result from publishing. Its owner-only cancellation marker persists independently of the ordinary vault request lock. Re-enable through a confirmed `automation-set-enabled` request with `enabled: true`. A compartment policy change or restoration into a new vault root requires explicit reauthorization. A root’s scheduling authorization is kept outside the vault backup. Pausing with `automation-set-enabled` and `enabled: false` applies after any current vault operation releases the lock.

## Controlled terminal

Open **Terminal** in the workstation with an unlocked compartment selected. Choose an application command or an approved local workflow. Mark copied agent suggestions as **Agent proposal** so their origin appears in the review. **Review command** shows the command, working scope, required permissions, accessible files, expected output, exact arguments, and network policy. **Run approved command** consumes the reviewed proposal and returns an exit result, output, and signed evidence receipt.

The terminal supports vault and record inspection, scoped search, pasted text and selected-file processing, document and index verification, mission listings and dossier generation, approved automations, runtime diagnostics, and classification simulation. Use the CLI terminal protocol for whole-vault encrypted backups. Those proposals require operator origin and a private absolute destination. Review reflects the selected compartment or the full vault for a backup. Local shell commands belong in the system terminal.

Use `./citadel terminal-commands VAULT COMPARTMENT` to list the CLI commands with a secure terminal prompt. Send other terminal operations and credentials through `./citadel request` on protected stdin. A plan expires after two minutes and binds its arguments, exact permissions, compartment policy, root session, and request channel. Send the same command, arguments, and origin with the returned plan ID and digest in the confirmed run request. The terminal’s selected-file command accepts a leaf `filename` and base64 `source` for up to 256 KiB of file bytes. Document proposals show the submitted representation’s digest and byte length. The vault records admitted operation IDs in its authenticated ledger.

To verify a run receipt, submit `terminal-receipt-verify` with the parsed receipt and an independently pinned vault signing public key. The optional parsed `result` binds the verification to the exact returned content. The receipt identifies the proposed and resulting data by digest. Save required receipts under the same access controls as the associated vault.

## Courier bundles

Use `courier-bundle-propose` in `./citadel request` to select 1–16 Public or Internal records from an unlocked compartment. Each item has an `id` and can include a reviewed replacement `title` or `body`. Include referenced records in the same selection. Citadel orders dependencies before their references and carries only the structured fields required to reconstruct supported records. Review every selected title, body, reference, and derived field. A document can include its exact original with `include_original: true`. It must be non-empty, no larger than 48 KiB, and free of title or body replacements. Without an attachment, the imported document contains the approved UTF-8 text. The complete plaintext bundle is capped at 96 KiB.

For a passphrase bundle select `local-stdout` and supply a separately conveyed `package_passphrase` at export. For recipient encryption use the recipient’s independently pinned `x25519:…` destination. Obtain your public identity with `./citadel courier-identity VAULT`. Submit the same selection and destination with `id`, `sha256`, and `confirmed: true` to `courier-bundle-export`. The five-minute authorization is consumed before returning the encrypted package. Transfer the returned `package` with any ordinary user-controlled transport.

Use `courier-bundle-review` with the encrypted package in the intended destination compartment. Supply the package passphrase or the independently pinned `trusted_sender` signing key. The review verifies the package and attached original bytes, prints the records without raw attachment bytes, and shows each effective destination classification. Send the reviewed `sha256`, `target_compartment`, `target_policy_version`, `reviewed_ms`, and `review_token` with the same package and credentials to `courier-bundle-import`, with `confirmed: true`. Review expires after five minutes and binds the exact manifest, sender identity, target compartment policy, and current root session. Import remaps references to new IDs, preserves provenance, and rejects duplicate package IDs in the destination compartment.

The version 2 format encrypts the manifest and records together. Recipient envelopes additionally sign the format, destination and ciphertext digest. Passphrase envelopes authenticate content through the encryption key shared by the participants. Existing version 1 single-text commands remain available. Recipients who decrypt a bundle can copy its contents. Those copies remain under the recipient’s control.

## Document processing

The file picker and drop target accept one non-empty file up to 256 KiB. CLI path import supports the original object size limit. Citadel seals and hashes the original first, then reads its authenticated bytes for extraction. Plain UTF-8 up to 256 KiB stays searchable, including Markdown, HTML, JSON, CSV and XML source. The workstation renders extracted text as text.

The Office processor selects a bounded set of UTF-8 XML parts from DOCX, XLSX and PPTX files up to 16 MiB. It supports transitional Office Open XML packages with matching content types. Word extracts paragraphs in the main document body. Excel extracts stored cell values and shared or inline strings, with formulas and their cached output omitted. PowerPoint extracts paragraph text from slides. Worksheets and slides follow the document’s declared internal relationships and preserve hidden labels. Embedded media, tracked deletions, macros, external links and alternate presentation content do not execute. PDF, non-Office ZIP, OCR, strict OOXML, and other rich media remain outside the extraction scope.

Office extraction uses an isolated macOS worker and a versioned Kujo XML processor. It examines at most 512 ZIP entries and returns up to 64 allowlisted parts, with 128 KiB per part, 288 KiB of combined XML, and 128 KiB of derived text. When a package is rejected or exceeds a processing bound, the original remains available and the workstation shows its processing status. The encrypted record stores the original digest, derived text digest, and segment part names, character spans, and digests. Evidence verification checks these alongside the original. Existing originals without a processing receipt remain readable.

## Private lexical search

Searches read one authenticated, unlocked compartment. Exact mode matches case-insensitive literal text. Phrase mode matches consecutive Unicode words within one field. Full-text mode requires every query word across title and body. Boolean mode accepts `all`, `any`, and `exclude` arrays of single words, with at least one positive term. Semantic and hybrid retrieval remain outside this implementation.

Optional filters are `kind` (including `entity`), case-insensitive `tag`, exact `classification`, `document_type` (the declared local import extension or a text/opaque fallback), and inclusive `from_ms` / `until_ms` record-creation timestamps. Boolean clauses and filters combine with AND. `collapse_duplicates: true` groups visible originals with equal SHA-256 digests. By default each record remains visible, including copies and conflicting evidence.

Title matches rank above body matches in exact and phrase modes. Full-text and Boolean ranking weight title occurrences more heavily and cap the contribution from repeated words. Ties use stable record identifiers. Results return `offset`, `limit`, `total`, excerpts, and ranges in Unicode scalar offsets. A result wholly within one verified document segment also carries its original digest, segment name, segment digest, and source span. Pagination is deterministic for an unchanged compartment. Writes can change subsequent pages. The workstation offers exact, phrase, and all-word controls, typed highlights, paging, and cancellation of a pending browser request. Server work observes a separate monotonic time budget and may continue after the browser disconnects.

The lexical index is stored inside the encrypted compartment catalog, without a plaintext or external sidecar. Successful record additions and revisions update compact per-record title/body term frequency tables. Older records, records exceeding per-entry bounds, and searches after a confirmed index drop remain available through bounded scans. A confirmed rebuild restores eligible entries. Verification checks stored payload hashes, source hashes, term counts and byte accounting. Each query uses at most 4,000 records and a 100–5,000 ms monotonic budget. A single bounded source operation can overrun the deadline between checks.

## Backup and recovery

Use `./citadel backup create VAULT DESTINATION` to take a full encrypted snapshot into an existing owner-only directory on local or explicitly selected mounted media. The destination must be separate from the live vault tree. Each destination directory holds one finalized snapshot per vault ID. Choose another directory for a new version. The CLI prompts for the vault passphrase without echo. The backup contains the encrypted catalog, its credential wrappers, the referenced original ciphertext, and an encrypted versioned manifest. Keep recovery tokens and trusted ledger checkpoints separately.

Run `./citadel backup verify VAULT SOURCE` to check the encrypted catalog, ledger, originals, and manifest. Older unmanifested backups are readable and report their format as `legacy-unmanifested`. `backup-health` accepts an optional JSON `max_age_ms`. It reports a valid snapshot as stale when its authenticated creation time exceeds the chosen age. Supply an independently retained `checkpoint` and `trusted_public_key` in JSON to require the snapshot to contain the checkpoint history. Read and transfer operations use a writable private source directory for the per-vault lock.

A JSON `max_bytes` bounds total referenced object ciphertext, defaulting to 8 GiB with a 64 GiB maximum. Catalog, manifest, and control file sizes have separate bounds. A failed transfer can leave a private `.citadel-backup-VAULT` or `.citadel-restore-VAULT` directory beside the final slot. Reissue the original JSON operation with `resume: true`, the same source, and the same bound. Citadel authenticates the staging plan, reuses exact verified copies, and removes recognized interrupted-write temporaries. If the source catalog changed or the plan is missing or unreadable, choose a new destination and retain the old staging directory for inspection.

Select an empty private `CITADEL_HOME` and use `./citadel backup restore VAULT SOURCE` to restore a separate live copy with the original vault ID. `./citadel backup rehearse VAULT SOURCE DESTINATION` restores and reopens a copy in an explicitly separate private scratch directory and returns its verification result. Finalization refuses any existing vault slot. Keep or remove the rehearsal copy according to your local retention policy.

Verify with either the backup’s passphrase or a recovery token enabled when that backup was made. Token-based restoration uses JSON with `recovery_token`, `new_passphrase`, and `confirmed: true`. The restored copy uses the replacement passphrase and requires a fresh recovery token to enable token recovery there. The backup retains the credentials valid when it was created. Losing all credentials and recovery material prevents recovery. Ordinary deletion removes filesystem names. Cryptographic erasure depends on eliminating every usable copy of the relevant keys and credential wrappers. SSD snapshots and separate backups can outlast local deletion.

## Storage maintenance

Run `./citadel storage-status VAULT` to report live records, original bytes, configured quotas, and pending ciphertext retirement. Run `./citadel storage-validate VAULT` to check catalog schema, scope and classification references, the ledger, stored originals, and lexical indexes. Validation reports unexpected object-directory entries separately.

Set a vault quota with a confirmed JSON `storage-quota` request. The `limits` object accepts `records` up to 100,000 and `original_bytes` up to 64 GiB. A missing or null field clears that limit. Zero permits no new usage above zero. Existing usage must fit before the new limits can take effect. Byte totals count live original plaintext bytes, including duplicate imports. Historical and pending ciphertext, copies, and staging overhead consume additional disk space. The vault catalog retains a separate 2.5 MB hard limit.

For deliberate deletion, call `storage-delete-plan` with 1–128 record IDs from one unlocked compartment. If retained records reference those IDs, include the dependent records in another review. To use age-based retention, first confirm `storage-retention` with the desired `age_ms`. Zero disables age-based proposals. Positive intervals range from one second to ten years. Review a batch with `mode: "retention"` and inspect the blocked IDs, which include evidence referenced transitively by retained records.

Apply the reviewed plan with `storage-delete` using its `mode`, `ids`, `expires_ms`, and `approval`, plus `confirmed: true`. A review lasts five minutes and binds the root session, scope, policy version, and exact records. Deletion rechecks references, removes index entries, and puts removed originals into authenticated retirement. A confirmed `storage-compact` clears pending retired ciphertext. Unreferenced files outside that inventory stay available for inspection. Local compaction leaves independent copies and backups under their own retention rules.

## Storage-key rotation

Verify a separate backup before rotation and keep enough space for a second encrypted copy of each affected object. A compartment rotation stages new ciphertext under a fresh compartment key. Vault rotation also replaces the catalog root and re-encrypts originals in all compartments, including locked ones, while preserving their access state. These are CLI operations. The native stream keeps decrypted chunks in memory. The protected ledger records activation and later retirement.

The old catalog remains usable if staging fails. Verification lists abandoned ciphertext as unreferenced. Once a new catalog activates, verification reports any old ciphertext still present under `retired_ciphertext_present`. A confirmed retirement retry removes only files named in the authenticated retirement list. Successful retirement unlinks the old files from the current vault. Snapshots, backups, and copies can retain them. Vault rotation retires the active recovery token. Create and store a replacement separately if needed.

Courier identity keys and the activity MAC and signing keys carry forward, preserving peer pins and trusted checkpoint ancestry. A storage rotation does not revoke copied identity keys. Suspend exchange or checkpoint signing if their custody is in doubt.

## Local analyst

Use the already installed model service in local-only mode and designate a Public compartment for inference.

```sh
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11435 OLLAMA_NUM_PARALLEL=1 ollama serve
```

Verify the Ollama startup message confirms that cloud features are disabled. Approved model tags are `qwen2.5-coder:1.5b-instruct` and `qwen2.5-coder:3b-instruct-q4_K_M`. Citadel traffic is fixed to this loopback authority and rejects redirects. Only Public excerpts enter the payload. The operator confirms that the query is also Public. The model chooses source ordinals from a short list. Kujo reconstructs citations and excerpts from originals and rejects invented ordinals. A model can still abstain or choose an irrelevant real source. No model receives tools, keys, or filesystem paths. Independent Ollama configuration and OS isolation remain the operator’s responsibility. [Ollama local-only configuration](https://docs.ollama.com/faq)

When attaching model-selected excerpts to a report, inspect the draft's Public question, model tag, approved payload digest, and linked originals. Compare each selected passage with the question before treating it as evidence. Existing drafts created before the question was recorded still open with their original references.

## Interrupted original export

If the process ends without a completion receipt, check the selected private destination before requesting another export. Verify an existing file against the SHA-256 digest in the reviewed request. The original authorization is already consumed when publication starts. If publication was interrupted before the destination appeared, look for an owner-only `.citadel-export-*` staging file in that directory and handle it according to the original's classification. The verified path uses exclusive rename on the tested macOS filesystem. [Crash evidence](../artifacts/publication-crash-verification.json), [Apple filesystem capability](https://developer.apple.com/documentation/foundation/urlresourcevalues/volumesupportsexclusiverenaming)

## Overwatch

The [Overwatch exchange reference](overwatch.md) covers authenticated local transfer, protected review, evidence registration, and the legacy aggregate format.

## Verify installed executable dependencies

On the verified Intel macOS build, run `./scripts/verify-dependencies --inventory` after building. The receipt identifies the current macOS build and absolute permitted install names. It hashes the Kujo executable, the Citadel native adapter, and the recursively referenced third-party libraries. The verifier rejects unrecognized relative linkage and requires a sealed, read-only system volume with authenticated root enabled before it trusts the platform libraries. Python 3.9 or later and the installed developer tools are required for this check. [Apple signed system volume](https://support.apple.com/guide/security/signed-system-volume-security-secd698747c9/web)

Keep an independently authenticated manifest with the trusted build's provenance. Run `./scripts/verify-dependencies --manifest /absolute/path/to/approved.json` on the installation and investigate any reported difference before use. Collecting an inventory from the same installation is useful for consistency tests. It cannot authenticate the origin of those bytes. Refresh approval after platform, runtime, or dependency changes. This check covers the static linked dependency graph on a trusted host. Signed distribution, toolchain provenance, dynamically loaded code, and protection against changes after verification remain separate controls.
