# Local API v1

Start `./citadel serve [PORT]` and use the authority and bearer printed by the listener. The default authority is `127.0.0.1:8787`. Use the separately printed listener access code as the bearer. Scripts can read `result.url` and `result.access_code` from the `--json` startup envelope. Send the access code as `Authorization: Bearer TOKEN` for every API request. Requests must use the exact loopback Host and, when present, the matching HTTP Origin. API responses use `Cache-Control: no-store` and omit CORS permissions.

The bearer expires after eight hours. Vault lockdown revokes the listener's protection epoch. Restart the listener after unlocking the vault through the CLI to obtain fresh credentials. The workstation's idle and visibility locks clear its in-memory vault credentials. Clients manage their own custody of bearer and vault credentials.

## Routes

| Method and route | Purpose |
|---|---|
| `GET /api/v1/capabilities` | Discover the current v1 route contract, operation groups, limits, and error codes. |
| `POST /api/v1/operations` | Run one registered operation. Send an object with an `operation` string. |
| `POST /api/v1/events` | Replay one bounded compartment activity page in server-sent event format. |

`api-capabilities` through the operations route returns the same capability document as GET. Responses from these routes carry `X-Citadel-API-Version: 1`. Successful JSON responses use an `ok: true` and `result` envelope. POST accepts the exact media type `application/json` and a maximum body size of 524,288 bytes. The listener admits one concurrent state operation and limits authenticated operation traffic to a burst of 32 with a refill of eight requests per second. Protection status and emergency vault lockdown remain available outside the shared request bucket and state-operation gate.

One admitted request may wait for the active operation, with a 400 ms wait budget. Requests beyond that slot and requests that exhaust the wait budget receive a busy response. The listener checks the session again before executing a waiting request. A request declined at admission returns HTTP 429 with `busy` or `rate_limited` and a one-second `Retry-After` header. The workstation repeats a scoped search once after the advertised wait. Cancel Search and session lock also cancel the pending retry.

Supply `vault` and `passphrase` for operations on an existing vault. Add `compartment` for scoped operations. The capability document identifies operations that accept a bearer without existing vault credentials. Vault creation still takes a new passphrase. Keep both credentials outside shell history, process arguments, and logs.

## Operation families

Use capability discovery for the complete allowlist and the [operator reference](operations.md) for operation-specific inputs.

- Vault and compartment management includes creation, inspection, rename of a vault, and credentialed lock and unlock.
- Documents and evidence include pasted text and selected-file import, inspection, original verification, bounded raster preview, annotations, scoped search, and lexical Analyst source retrieval.
- Notes, entities, claims, relationships, findings, events, dossiers, missions, and saved conversations use typed record operations. `model-schema` describes the information model. `model-read` reads supported records and scoped policy, authorization, and workflow views. `model-list` pages supported record types.
- Activity uses compartment-scoped replay or the existing vault-level `activity` operation. Diagnostics include listener capabilities and protection status.
- Workflows expose scoped listing, controlled terminal planning and execution, and report scheduling. Sensitive procedures, including model execution, backup, filesystem imports, and reviewed export, use the CLI.

`analyst-profile` returns the configured loopback profile. In a model-enabled Public compartment, `analyst-review` accepts `query`, `retrieval_query`, `model` and optional `report_draft_title`. It returns the exact payload, source receipts, destination, digest, review ID and expiry. `analyst-discard-review` discards an unused review in the selected compartment. Both operations work without contacting the provider. Use the terminal approval command to execute a review. The vault stores the review inputs in its encrypted catalog until consumption or discard. Creating another review removes expired review inputs in that compartment.

Saved model turns expose `model_receipt.evidence_assessment` with the outcome and number of reviewed candidates. The terminal's JSON approval result includes the same `evidence_assessment` object. Its state can be `no-public-candidates`, `model-abstained`, or `model-selected-candidates`. Earlier saved turns can lack this field. [Analyst operation](operations.md#local-analyst)

Conversation operations take a selected `compartment`. Create with `title` and an optional document or mission ID in `subject`. List with optional `query`, `offset`, and `limit`. Read with a version `id` to receive `citadel-conversation/v1`, the ordered turns, and the latest `context_after` reset. Append `body` and optional document `refs` to the current `id`, reset the current `id`, or branch from a saved `id` with a new `title`. Model review can include a current Public version in `conversation`. The approved terminal command saves the outcome under a new version ID. Deletion uses `conversation-delete-plan`, then the returned selection and approval with `confirmed: true` through `conversation-delete`.

`analyst-performance` returns up to 24 completed runs for the selected compartment, newest first. Each includes the approved model tag, completion status, `elapsed_ms`, `provider_contacted`, and a `usage` object. Available counts use `input_tokens`, `cached_input_tokens`, and `output_tokens`. Provider duration fields use nanoseconds. Missing or invalid provider fields are omitted.

For `document-preview`, supply a document `id` and its `compartment`. PNG, JPEG, GIF and TIFF originals up to 16 MiB can return an isolated, single-frame PNG raster with `type`, base64 `encoded`, and `rendered: true`. Send `rendered: true` for PNG originals up to 128 KiB to request the raster. Omit it to receive the original PNG bytes under the existing API contract. Eligible PDF records accept a one-based integer `page` (default `1`) and return one page as an `image/png` with `page` and `pages` for navigation. The PDF renderer allows up to 16 MiB and 64 pages per source. Both renderers cap output at 576 pixels on the longest edge and 300 KiB. For TIFF, send a one-based integer `image_page` to receive `page` and `pages` with the PNG. For GIF, send a one-based integer `image_frame` to receive `frame`, `frames`, and `duration_ms` with the still PNG. GIF delays are constrained to 150–10,000 milliseconds. TIFF and GIF limits are 128 pages and 128 frames respectively. Send one position field per request. Preview errors leave the encrypted original intact.

For `claim-assess`, `support_groups`, `contradiction_groups`, and `shared_digests` retain the byte-level SHA-256 groups. `source_lineage_counts` counts documents together when their original digests match or their local catalog records link them through reviewed redactions with matching source and output digests. An unredacted copy from a pinned Courier sender or authenticated Relay member also uses its reported original digest for grouping. The lineage check follows up to 32 links per document within its compartment. Reports and corroboration charts use those counts. The assessment preserves operator evidence labels and leaves independence unverified.

## Courier

`records` accepts an optional `title_contains` string up to 180 UTF-8 bytes. It matches the trimmed term as a case-insensitive literal substring of titles in the selected compartment. `total` counts matching records before `offset` and `limit` are applied. The response echoes a nonempty `title_contains` value.

`courier-bundle-candidates` lists Public and Internal records in the selected compartment. Use `offset` and `limit` to page, or pass an exact `id` to resolve a referenced record. Results include evidence references and whether an original is eligible for attachment.

The workstation uses the same `courier-bundle-propose`, `courier-bundle-export`, `courier-bundle-review`, and `courier-bundle-import` operations as the CLI. `courier-bundle-discard` takes the pending export ID in the same compartment and returns whether it discarded the review. The export operation returns an encrypted envelope for local download or copy. It uses the reviewed selection, digest, destination, and explicit confirmation. Import uses the reviewed envelope and current destination policy. [Courier operator reference](operations.md#courier-bundles)

## Managed recovery

The workstation Recovery group uses the current vault credentials and private locations configured at listener startup. It accepts opaque storage slots. The service resolves the paths and invokes the existing backup and recovery verifier. [Operator configuration](operations.md#backup-and-recovery)

- `workstation-backup-list` returns backup and rehearsal slots with their completion states.
- `workstation-backup-health` takes a completed `slot` and optional `backup_passphrase`, `max_age_ms`, and `require_manifest`. Set `require_manifest: true` to accept only a validated versioned manifest. The response reports the `backup_format`, encrypted `vault_format` version, and referenced `ciphertext_bytes`. For versioned backups it also reports `age_ms` and the applied `max_age_ms`. A zero age limit checks integrity without marking the snapshot stale.
- `workstation-backup-diagnose` takes a managed `slot` and the same optional verification fields, plus `max_bytes`. Read `result.verified` for the outcome of a completed check. A failed check returns a stable `code` and a bounded `message`. Successful checks return backup health, format, age, and verified original counts. Filesystem paths, recovery tokens and kits, and trusted checkpoint checks require the CLI.
- `workstation-backup-review` accepts `action` equal to `create`, `resume`, or `rehearse`. Resume and rehearsal take a `source_slot`. Create and rehearsal can specify `max_bytes` for referenced original ciphertext. The default is 8 GiB, with a maximum of 64 GiB. Resume uses the limit from its authenticated staging plan. The review returns the source and destination, the slot, the approval, its expiry, and the applied `max_bytes`.
- `workstation-backup-run` takes the reviewed `action`, `slot`, `source_slot`, `approval`, `expires_ms`, and `confirmed: true`. Echo a reviewed custom `max_bytes` for create or rehearsal. An omitted limit uses the default for create or rehearsal and the original limit for resume. Rehearsal can take a separate `backup_passphrase`. Review binds the listener, vault revision, source, destination, and byte limit.

For incremental creation, pass a completed `base_slot` to `workstation-backup-review` and echo it in `workstation-backup-run`. The review binds that slot and the digests of its catalog and manifest. Confirmation can include `base_passphrase` for an earlier backup credential. The service resolves the base within the configured backup root, rechecks its fingerprints during transfer, and reports `cloned_objects`.

## Missions

Use `record-add` with `kind: "mission"` to create a draft. `mission-list` pages current revisions in the selected compartment. `mission-read` accepts a version `id` and returns the plan, tasks, evidence references, linked workflows, available transitions and up to 32 versions of history.

With the current version `id`, send `mission-update` with one of these actions. Each successful change returns a new version ID.

| Action | Fields |
|---|---|
| `plan` | `plan` with keys `scope`, `required_inputs`, `assigned_workflows`, `research_questions`, `evidence_requirements`, `acceptance_criteria`, `approval_requirements`, `findings`, or `deliverables`. Each value is text up to 768 UTF-8 bytes. Optional `objective`, `references`, and `workflow_ids` replace those values when supplied. |
| `task-add` | `task` with required `title` and optional `assignee`. Each mission supports 24 tasks. |
| `task-update` | `task` with its `id` and any of `title`, `assignee`, and `status`. The statuses are `pending`, `in-progress`, `completed`, and `cancelled`. |
| `transition` | `status` from the current mission's `transitions`. |

The plan accepts up to 31 scoped evidence records and 12 scoped workflow IDs. The activity ledger records each accepted change. Lifecycle changes, task assignments and workflow links are local planning actions. Workflow execution follows the existing controlled workflow permissions.

For eligible WAV originals, the same operation accepts an integer `start_frame` (default `0`). It returns `type: "audio/wav"` and a base64-encoded 16-bit PCM excerpt, with `sample_rate`, inclusive `start_frame`, exclusive `end_frame`, `total_frames` and `window_frames`. Use `end_frame` to fetch the next window while it is less than `total_frames`. A response is at most three seconds and 300 KiB. The host authenticates the original before passing it to the worker. The API sends `Cache-Control: no-store`.

For eligible MP4 and M4A originals, `document-preview` accepts a zero-based integer `movie_block` (default `0`). It returns a base64 `encoded` block up to 256 KiB of a verified playback derivative. Use `block`, `offset`, `bytes`, and `total_bytes` to collect the blocks in order. Verify `original_sha256` against the source record and `preview_sha256` against the reassembled playback bytes. Each block uses the same `type`, either `video/mp4` or `audio/mp4`, and the same digests. Citadel authenticates the entire original before preparing each block.

`import-selected-file` accepts `ocr: true` for PDF, PNG, and JPEG files. The response includes `details.processing.ocr` and labels recognized parts with `method: "ocr"`. Status is `extracted`, `no-text`, `not-needed`, `unavailable`, `limit`, or `rejected`. The encrypted original remains available in each case. The browser upload cap of 256 KiB still applies. Omit `ocr` for ordinary import.

`import-selected-files` accepts `files`, an array of one to 16 objects with `filename` and base64 `source`, plus optional `title` and `relative_path`. The relative path ends in the filename and cannot contain dot segments. The API accepts up to 256 KiB per file and 320 KiB of decoded data per batch. Classification and tags apply across the selected compartment. Success returns `batch_id`, `original_bytes`, and record receipts. The catalogue and activity ledger publish one batch commit. Server-side path and directory imports use the local CLI.

`import-selected-archive` accepts a `.zip` filename and base64 `source` up to 256 KiB decoded. It takes the same classification and tags as batch import and accepts an optional `title` for the archive. The result adds `archive_id` to the batch receipt. Its first record preserves the submitted archive. The subsequent records contain member evidence with a relative path, archive ID and archive digest. Member evidence verification also checks the preserved archive and returns `archive_verified` on success. The server does not accept a filesystem path for this API operation.

The existing selected-file and batch operations accept `.eml` and `.mbox` files. Eligible imports use `eml-text/v1` or `mbox-text/v1` with the existing document processing receipt. The receipt names the message and header or text part. The original remains verifiable when processing reports `mail-rejected` or `mail-size-limit`. Browser uploads retain the existing byte limits.

The same file operations accept WAV, MP4, MOV and M4A. Supported metadata appears in a versioned `*-metadata/v1` processing receipt with audio, container or track sections. An unavailable derivation returns `media-metadata-unavailable` and keeps the original verifiable through `evidence-verify`.

Saved HTML and MHTML files use `html-text/v1` or `mhtml-text/v1`. Section citations identify the page title or a numbered body section. Empty, rejected and oversized derivations leave the encrypted original available for evidence verification.

Validated UTF-8 datasets use `json-structured/v1` or `csv-structured/v1`. The receipt binds numbered source spans to the original and the exact document text after optional byte-order mark removal. Processing statuses `structured-rejected` and `structured-size-limit` keep the encrypted original available for verification.

The same receipt and failure statuses apply to `xml-structured/v1` and `yaml-structured/v1`. XML citations identify source elements. YAML citations identify top-level mapping or sequence entries.

Markdown uses `markdown-sections/v1`. Recognized code files use `source-code-lines/v1` with one-based inclusive `line_start` and `line_end` values on each source section. For code hits, `search` returns the matched lines in `source`. A match inside one section also carries `part`, `part_sha256` and the section-relative offsets.

The `search` operation accepts `mode: "semantic"` or `"hybrid"` with a `query` and the usual filters and pagination. Each returns a `semantic` coverage object with the model identifier, indexed and complete record counts, excerpt count, and `minimum_similarity_milli`. A vector match also has `semantic_score_milli`. The integer offsets in each hit use Unicode scalar positions. `semantic-status` reads coverage for the selected unlocked compartment. The CLI refreshes, verifies, or drops vectors. The API does not admit semantic maintenance or return stored vectors. [Operator commands](operations.md#optional-semantic-and-hybrid-search)

The redaction operations use the selected `compartment` and document `id`. `document-redaction-preview` returns the exact candidate text, inherited classification and receipt. It accepts an optional `title`, an `excerpt` with zero-based Unicode `start` and exclusive `end`, and arrays named `ranges`, `literals`, `patterns`, `entities`, and `fields`. Manual ranges use offsets within the excerpt. `entities` contains scoped entity record IDs. `fields` contains paths into a complete JSON document, with string object keys and zero-based integer array indexes. Review JSON field redaction separately from text selections.

Send the same selectors to `document-redaction-save` with `confirmed: true` and the preview's `receipt.review_sha256`. Saving a matching review again returns the same record. `document-redaction-history` lists the selected source's saved copies. `document-redaction-verify` takes a redacted copy ID, checks its object and text digests, and reports `source_verified` when the original is still present and verifies. Export uses the existing authorized procedures.

For PDF redaction, send `format: "pdf"` and a `regions` array of objects with `page`, `x`, `y`, `width`, and `height`. Page numbers start at 1. Coordinates are integer fractions of the rendered page in units of 1/10,000 from the top-left corner. The preview returns `page`, `pages`, and an `encoded` PNG regenerated from the candidate PDF. The receipt binds the digest of the whole candidate. Set `page` to review any page without changing the digest. Save with the same regions and receipt, then use the approved binary file export against the copy ID.

Records use optional `offset` and `limit` of 1 to 100. Model listings allow limits of 1 to 50. Search allows 1 to 40 per page. Each operation validates its own filters and sort semantics.

## Compartment activity

Send the vault credentials and `compartment` with optional `after` and `limit`. `after` is an integer cursor from the same compartment, starting at zero. `limit` is 1 to 64 and defaults to 30. Supply `tail: true` instead of `after` for the latest page. The authenticated ledger is verified before the service publishes entries. Cursors number events inside the selected compartment and exclude gaps from other scopes.

For JSON, use the `activity-feed` operation. The result has `events`, `next_cursor`, and `has_more`. For SSE, send the same fields directly to the events route. Each `activity` event carries its cursor as the SSE ID and includes the action, timestamp, and subject. A final `checkpoint` event carries the page cursor and `has_more`. Each response ends after one page. Reissue a credentialed POST with the checkpoint cursor to continue. Use the current cursor only within the same vault and compartment.

## Errors

Failures return JSON with `ok: false`, a stable `code`, and a human-readable `error`. An events request returns the same JSON errors before publishing an SSE response.

| Status | Code | Meaning |
|---|---|---|
| 400 | `invalid_request` | Invalid JSON, request envelope, or credential shape. |
| 400 | `operation_failed` | The authenticated service rejected the operation. This also covers invalid credentials or unavailable scope. |
| 403 | `authorization_required` | Host, Origin, bearer, or protection epoch checks failed. |
| 403 | `operation_unavailable` | The operation is outside the listener allowlist. |
| 413 | `request_too_large` | The request exceeded the API byte limit. |
| 415 | `unsupported_media_type` | The request requires `application/json`. |
| 429 | `busy` | Another request holds the state-operation gate. |
| 429 | `rate_limited` | The listener's request bucket is exhausted. |

429 responses include `Retry-After: 1`. Retry a write only when its previous result is known. The listener is loopback-only. The operating system still governs other processes and browser extensions with equivalent local access.

## Progressive network data

Request the `visualization` operation with dataset `relationships`, `lineage`, `versions`, or `information-flow`. The first page uses a `limit` from 1 through 60. The reply contains a `page` object with the returned item count, `offset`, `limit`, `revision`, and `next_offset`. Request the next page with the same scope, dataset, optional selected record, and limit. Send the previous response's `next_offset` as `offset` and include its `revision` unchanged. A null `next_offset` marks the last page. An edge carries both endpoints on its own page, so endpoints can appear on multiple pages. An entity also counts as a graph entry when the relationships dataset includes it.

A change to the selected compartment's record order or policy invalidates later pages. Reload the first page after an expired revision. Changes in other compartments leave the page revision available. Requests without paging fields still receive a bounded legacy window. The browser loads 24 entries at a time and filters the entries already displayed.

## Local diagnostics

An authenticated workstation can request `diagnostics-status`, `diagnostics-check`, `diagnostics-history`, and `diagnostics-support` with a vault and active compartment. The check requires `confirmed: true` and records bounded verification results. The support response contains only fixed metadata and check states. The explicit Ollama inventory probe is available from the CLI. [Diagnostics contract](diagnostics.md)
