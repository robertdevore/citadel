# Vault formats v1 and v2

The mode-0700 root contains one directory per randomly generated, 24-character opaque vault ID. A vault directory contains `vault.json`, `objects/`, and an advisory lockfile. Object names are opaque. The filesystem retains approximate sizes, counts, timestamps, storage patterns, and opaque identifiers.

## Key custody

A fresh Kujo OS-CSPRNG token generates a 256-bit vault root. Argon2id 1.3 derives a 32-byte wrapping input with 3 operations, 64 MiB of memory, and a random 16-byte salt. Kujo HMAC-SHA256 binds the input to the format purpose and vault ID. Kujo AES-256-GCM wraps the root and encrypts the catalog with separate HMAC-derived contexts. V2 additionally separates its catalog encryption context from v1. Kujo AES takes a key string and SHA-256 hashes it into its internal key. AES nonces come from the installed runtime. The credential envelope and catalog publish in a single atomic replacement.

Optional recovery uses a 256-bit random token with its own wrapping context. Store it offline. Recovery reset rewraps the same data keys and retires the active recovery wrapper. Older snapshots and backups retain their original wrappers. Loss of all valid credentials and recovery material prevents access.

V2 holds four separately scoped long-lived keys in the encrypted catalog for activity MAC, checkpoint signing, Courier recipient exchange, and Courier signing. New vaults generate them independently. Migrated v1 vaults carry forward their existing derived identity keys. Vault storage rotation preserves these keys to maintain trust continuity.

Every compartment holds a random key inside the encrypted catalog. The application derives a distinct secretstream key per object. The catalog is an authenticated unit under the vault root. The OS account and the unlocked application can access its full contents. Operational users can scope and lock compartments within the app.

## Stream and metadata

Object bytes start with ASCII `CITADEL1` and the 24-byte libsodium secretstream header. Each frame has a three-byte big-endian ciphertext length and XChaCha20-Poly1305 authenticated contents. Frames carry up to 64 KiB of original bytes. Every frame binds the vault, compartment and logical object ID as additional authenticated data. A rotated object also binds its new physical storage ID. The final authenticated frame is empty and must end the file. SHA-256 receipts cover exact plaintext bytes. The current object ceiling is 2 GiB, and the serialized plaintext catalog ceiling is 2.5 MB.

Plaintext and keys travel between the Kujo VM and narrow C host through anonymous pipes. The shipped runtime implements `spawn_process(stdin)` with a private disk-backed spool that is unlinked before spawn, so Citadel avoids that interface for protected material. Native buffers are wiped where controlled. Kujo, C stdio, browser memory, swap, and operating-system dump facilities have independent residual risks.

The native adapter verifies streams without writing plaintext to disk. An explicitly approved original export is the sole exception. It stages the original in the target private directory before final publication, verifies the digest, then publishes it by exclusive rename on supported macOS filesystems. Publication removes the staging name in the same operation. A cleanup worker watches a private socket and checks the staging inode before unlinking it on exporter exit. Loss of both processes before publication can leave a mode-0600 file named `.citadel-export-*` in that directory. The app excludes storage and installation directories as plaintext export destinations.

## Atomicity and checkpoints

Per-vault advisory locking serializes live vault operations. Objects publish before catalog replacement. After an interruption, verification lists any ciphertext left without a catalog reference. The app preserves those files for inspection. Vault checks detect missing or modified referenced objects, and backup verification independently authenticates copied objects.

The ledger includes a SHA-256 MAC per entry chained to the prior tag. A separate derived Ed25519 key signs checkpoint bytes, and an external verifier supplies a trusted public key. Compare a verified external checkpoint against a current vault to detect rollback past that checkpoint. The current design depends on operator custody of the checkpoint and key outside the rollback boundary.

The storage format uses an encrypted catalog and streaming objects. The app reads authenticated envelope/catalog pairs at versions 1 and 2 and creates new vaults at v2. A successful storage-key rotation of a v1 vault activates v2 atomically. A v1-only client rejects v2 before opening the catalog. The credential wrapper, document records and stream format retain their existing versions.

During rotation, original streams are authenticated and re-encrypted in one bounded-memory pass. Each replacement is verified against its original digest and byte count before the catalog points to it. The old storage IDs remain authoritative until the new catalog is durable. The new catalog records the superseded storage IDs until retirement succeeds. Pre-activation interruption can leave unreferenced encrypted files. Post-activation interruption is recoverable by repeating retirement under the active credentials.

## Catalog maintenance

Optional vault quotas and compartment retention intervals live in authenticated catalog fields. Existing catalogs use unset quotas and disabled age retention. The app checks quotas before sealing an original, enforces the byte allowance inside the native stream, and checks live usage again before publishing a catalog. A multi-record Courier import checks its complete planned growth before creating objects.

Optional Relay membership is an authenticated catalog field separate from Courier identities and ledger keys. It contains the local device seeds, an authority seed on an authority vault, the signed membership head, and bounded pending device challenges. Restore preserves keys and the signed head and clears pending challenges. The restored vault requires an independently confirmed head before Relay actions can resume. [Relay operation](synchronization.md#local-membership-commands)

Relay transfers store per-compartment outgoing batches, the latest accepted sequence and receipt per writer, and an origin inventory for the installed replicas. Receipt publication and replica metadata share one catalog update. Object materialization precedes the catalog update and uses the same encrypted staging and orphan detection as other imports. Receipt state advances within one membership generation. A restored vault must move to a newer membership generation before it can exchange batches. [Relay transfer](synchronization.md#reviewed-record-transfer)

Optional semantic indexes reside in the compartment's authenticated catalog fields. Each record entry binds its source fields to a SHA-256 digest, records original Unicode excerpt ranges, and stores bounded compressed numeric vectors for a pinned model revision. A catalog without this field reads as an empty semantic index. Reviewed deletion prunes the entries in the same catalog replacement as their records. Encrypted backups retain the index present when the snapshot was taken.

A reviewed deletion performs one catalog replacement for records, index entries, policy revision, approvals, and the retirement inventory. Compaction only unlinks ciphertext named by that inventory after checking for live references and synchronizing the catalog directory. An interruption between unlinks leaves a repeatable authenticated inventory.

## Backup manifest v1

Versioned backups encrypt a `citadel-backup/v1` manifest under a domain-separated vault key. It records the snapshot ID and timestamp, vault format, exact encrypted catalog digest and byte count, ledger head and length, and original object identities with ciphertext and plaintext checksums and sizes. The backed-up encrypted catalog binds the snapshot ID and requires the manifest. Restore removes that marker when creating the live catalog.

Backup and restore stage under destination-local directories with an encrypted, source-bound plan. After verifying and synchronizing the staged files, the native adapter publishes the whole directory with an exclusive rename and syncs its parent. Resume authenticates the plan before reusing verified files. An interruption before the plan becomes durable can require a fresh destination.

## Courier bundle v2

The canonical Kujo JSON payload contains `version`, `package_id`, `created_ms`, `source_vault`, `source_compartment`, `destination`, `classification`, and ordered `records`. Each record contains its source ID, kind, title, body, classification, selected references, supported structured details, a redaction flag, an optional source-original digest and optional attachment, and a SHA-256 digest of the canonical entry with its digest field omitted. Attachments carry base64 data, byte count, source SHA-256, and a document format hint. Import verifies attachment bytes before review, assigns local record IDs, and preserves source IDs and digests as provenance. A redacted record omits the original bytes and source-original digest.

The passphrase envelope `citadel-courier/bundle-passphrase/v2` carries an Argon2id salt and AES-GCM ciphertext. The derived key uses the envelope format as a domain label. The recipient envelope `citadel-courier/bundle-recipient/v2` carries the sealed-box ciphertext, recipient X25519 destination, sender Ed25519 public key, and signature. The signature covers the canonical JSON array of envelope format, destination, and SHA-256 of the serialized ciphertext string. Recipients supply an independently pinned sender key. These domains differ from the single-text exchange formats.
