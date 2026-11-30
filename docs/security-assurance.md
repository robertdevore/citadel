# Security assurance

Citadel is a synthetic-data development milestone on Intel macOS. Independent review, packaging and production release remain open.

| Implemented property | Verified method and boundary | Residual risk or unverified assumption |
|---|---|---|
| Encrypted catalog and authenticated originals | Native verification exercises Ed25519 known answers, changed ciphertext, wrong key or context, key rotation, and backup restore. | Independent format, nonce and key lifecycle review remains required. A valid old vault copy can remain usable. An independent ledger checkpoint is needed to detect whole-vault rollback. |
| Compartment scope, classification and approvals | CLI, API, workstation and worker fixtures exercise wrong scope, stale and tampered approvals, and policy changes. | Same-account access to an unlocked session is trusted. Cross-platform isolation is unverified. |
| Local handling and reduced plaintext persistence | Synthetic canaries examine persisted vault and backup files and text evidence. The workstation clears protected views on lock. | OS caches, process memory, crash capture, plaintext exports and copies outside Citadel require separate review and operator controls. |
| Supervised provider and research access | Loopback and transport fixtures exercise exact approval, bounded concurrency, revocation, and offline cancellation. Model responses must resolve to approved excerpts. | Both approved model tags failed the live semantic relevance gate. One selected an irrelevant instruction-bearing memo for an answerable question, and the other cited it when abstention was expected. |
| Recovery and durability | Fresh-root restores, checkpoint validation, interrupted staging, and a disposable disk-pressure run exercised recovery. | Systematic interruption testing and supported-filesystem matrices remain open. |
| Bounded Office parsing | The macOS fixture verifies post-sandbox denial of new file and loopback access, input limits, and archive validation. | The tested pure-computation profile is deprecated. Independent confinement, platform coverage and packaged behavior remain open. |

Production signoff requires independent cryptography, application security, storage and recovery, and model quality reviews. Record the exact supported target and verification evidence before updating maturity. [Formal gates](release-gates.md), [threat model](threat-model.md), [privacy audit](privacy-audit.md), [intelligence evaluation](intelligence-evaluation.md)
