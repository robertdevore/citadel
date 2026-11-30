# Operator reference

## CLI and workstation

`./citadel help` lists direct commands. Remote clients are outside this interface. For the full CLI use `./citadel request` with a single JSON object on stdin, then close stdin. For protected commands supply `operation`, `vault` and `passphrase`, plus `compartment` for scoped operations. API and CLI return JSON operation results. Keep requests containing secrets away from shell history, arguments, environment variables, and saved logs. Direct CLI commands carry vault IDs, labels, paths, and search arguments in the OS process list. Use a protected stdin producer when those values are sensitive.

The optional listener is `127.0.0.1:8787` by default. `POST /api/v1/operations` accepts bounded JSON with exact `Content-Type: application/json` and `Authorization: Bearer TOKEN`. Requests with an Origin must use the workstation origin. The Host must match the selected loopback authority. The token is generated for that listener and expires after eight hours. Protected operations also require the vault passphrase. The listener serves no CORS permission, marks responses `no-store`, and permits one active state operation per server. Malicious local processes and browser extensions with equivalent OS access remain outside the boundary.

Browser operations cover vault creation and access, compartment creation and lock state, record creation and inspection, search, pasted text and selected-file import, source-part inspection, graph and timeline lists, retrieval, activity, and evidence verification. Backup, restoration, Courier, import by filesystem path, original export, signed checkpoints, and provider transport use explicit CLI operations.

| Operations | Arguments beyond the common fields |
|---|---|
| `vault-create`, `vault-list`, `vault-info`, `vault-rename`, `vault-archive`, `vault-unarchive` | `name` on create or rename. List returns opaque IDs. |
| `vault-lockdown`, `vault-unlock`, `protection-status` | Lockdown requires `confirmed: true` and the selected vault credential in the API. Unlock requires the vault credential. Status needs only the listener bearer in the API. |
| `compartment-create`, `compartments`, `compartment-lock`, `compartment-unlock`, `compartment-policy` | `name` and minimum numeric `classification` on creation. Policy accepts classification increases and `model_enabled` for Public scopes. |
| `import-file`, `import-text`, `evidence-verify` | `title`, `source` (absolute path or text), optional `classification` and `tags`. Verification accepts `id`. |
| `import-selected-file` | `title`, `filename` (basename), `source` (standard base64 of up to 256 KiB), optional `classification` and `tags`. The listener receives file bytes from the workstation picker or drop target. |
| `records`, `inspect`, `record-add`, `record-revise` | Optional `kind`, `offset`, `limit` on listings. Add uses `kind`, `title`, `body`, `refs`, `details`, and classification. Revise takes `id` and changed fields. |
| `search` | `mode`, `query` or Boolean term arrays, optional filters, and `offset` / `limit`. |
| `index-verify`, `index-rebuild`, `index-drop` | Check or maintain the encrypted lexical index in the selected compartment. Rebuild and drop require `confirmed: true` and use the CLI. |
| `graph`, `timeline`, `claim-assess`, `mission-brief` | Claims and hypotheses accept document IDs in `details.support` and `details.contradiction`. Assessment takes `id`. Mission briefing takes mission `id` and a dossier `title`. |
| `verify`, `activity`, `ledger-checkpoint`, `ledger-checkpoint-verify` | Signed verification supplies `checkpoint` and `trusted_public_key`. The standalone checkpoint verifier requires those fields and uses no vault credential. |
| `backup-create`, `backup-verify`, `backup-restore` | Set `destination` or `source` to a private absolute directory, excluding the opaque vault ID. Restore selects a different `CITADEL_HOME`. |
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
| `overwatch-import` | `authorized: true`, `title`, untouched bundle JSON as `source`, and separately reviewed `expected_digest`. |

## Session protection and offline operation

Run `./citadel lockdown VAULT` to lock a selected vault or `./citadel lockdown --all` to lock the data root, including vaults created under that policy. The owner of the local data root can run either command without a vault passphrase. The workstation’s **Lock down vault** button applies the selected-vault policy using the open vault’s credentials.

Both forms revoke every listener bootstrap token and outstanding export, Courier, and analyst approval in that root. The policy persists across restarts. Run `./citadel vault-unlock VAULT` and enter the current passphrase for each vault you want to reopen. Restart the listener to receive a new URL. An admitted operation can complete a local write while lockdown is taking effect. Protected results still pending at the response check are discarded.

The workstation clears its open view and aborts the pending browser request when the operator clicks **Lock**, the configured idle interval expires, or the listener reports revocation. Start the listener with `CITADEL_IDLE_SECONDS` set to 5–3,600 seconds to change the default of 300, or `CITADEL_LOCK_ON_HIDDEN=1` to also lock the view when it becomes hidden. Idle time includes time spent asleep. Window closure discards that page’s session, and the listener URL expires separately. There is no native sleep or OS session-lock integration.

Run `./citadel offline on` to disable the separate analyst model connection or `./citadel offline off` to permit its usual approval workflow. `./citadel protection-status` reports the effective policy. The local browser listener, encrypted storage, search, deterministic analysis, and local backups remain available while offline. A policy change invalidates existing analyst approvals. Activating offline mode or lockdown terminates an active Citadel model worker and discards its response. An independent model service can retain bytes it already received or continue its own computation.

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

## Overwatch

The recognized envelope is `overwatch.environment-summary/v1` from `overwatch/0.1.0`. The importer validates aggregate series, ranges, digest equality, and duplicate payloads within the compartment. Imports have a Confidential floor. The resulting evidence can be referenced by timeline, mission, and dossier records. SHA-256 verifies the unchanged aggregate payload. The independently reviewed digest does not prove who produced it. Raw sensor evidence, third-party identifiers, and live or scheduled collection are outside this contract.
