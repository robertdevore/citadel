# Vault format v1

The mode-0700 root contains one directory per randomly generated, 24-character opaque vault ID. A vault directory contains `vault.json`, `objects/`, and an advisory lockfile. Object names are opaque. The filesystem retains approximate sizes, counts, timestamps, storage patterns, and opaque identifiers.

## Key custody

A fresh Kujo OS-CSPRNG token generates a 256-bit vault root. Argon2id 1.3 derives a 32-byte wrapping input with 3 operations, 64 MiB of memory, and a random 16-byte salt. Kujo HMAC-SHA256 binds the input to the format purpose and vault ID. Kujo AES-256-GCM wraps the root and encrypts the catalog with separate HMAC-derived contexts. Kujo AES takes a key string and SHA-256 hashes it into its internal key. AES nonces come from the installed runtime. The credential envelope and catalog publish in a single atomic replacement.

Optional recovery uses a 256-bit random token with its own wrapping context. Store it offline. Recovery reset rewraps the same data keys and retires the active recovery wrapper. Older snapshots and backups retain their original wrappers. Loss of all valid credentials and recovery material prevents access.

Every compartment holds a random key inside the encrypted catalog. The application derives a distinct secretstream key per object. The catalog is an authenticated unit under the vault root. The OS account and the unlocked application can access its full contents. Operational users can scope and lock compartments within the app.

## Stream and metadata

Object bytes start with ASCII `CITADEL1` and the 24-byte libsodium secretstream header. Each frame has a three-byte big-endian ciphertext length and XChaCha20-Poly1305 authenticated contents. Frames carry up to 64 KiB of original bytes. Every frame binds the original vault, compartment, and object ID as additional authenticated data. The final authenticated frame is empty and must end the file. SHA-256 receipts cover exact plaintext bytes. The current object ceiling is 2 GiB, and the serialized plaintext catalog ceiling is 2.5 MB.

Plaintext and keys travel between the Kujo VM and narrow C host through anonymous pipes. The shipped runtime implements `spawn_process(stdin)` with a private disk-backed spool that is unlinked before spawn, so Citadel avoids that interface for protected material. Native buffers are wiped where controlled. Kujo, C stdio, browser memory, swap, and operating-system dump facilities have independent residual risks.

The native adapter verifies streams without writing plaintext to disk. An explicitly approved original export is the sole exception. It stages the original in the target private directory before final publication, verifies the digest, then links without overwrite. A crash can leave a mode-0600 file named `.citadel-export-*` in that directory. The app excludes storage and installation directories as plaintext export destinations.

## Atomicity and checkpoints

Per-vault advisory locking serializes all app operations. Objects publish before catalog replacement. After an interruption, verification lists any ciphertext left without a catalog reference. The app preserves those files for inspection. Vault checks detect missing or modified referenced objects, and backup verification independently authenticates copied objects. Backups and restores publish the catalog last into previously absent slots. A partial slot omits the manifest and requires deliberate operator handling before retrying that destination.

The ledger includes a SHA-256 MAC per entry chained to the prior tag. A separate derived Ed25519 key signs checkpoint bytes, and an external verifier supplies a trusted public key. Compare a verified external checkpoint against a current vault to detect rollback past that checkpoint. The current design depends on operator custody of the checkpoint and key outside the rollback boundary.

The storage format is an encrypted catalog and streaming objects. This build has no SQLite or plaintext cache. Format and record version 1 are explicitly checked. No prior schema requires migration. The format is development-stage and has no guarantee of future compatibility.
