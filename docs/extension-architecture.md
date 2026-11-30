# Citadel extension architecture

Citadel can add modules in this repository around its existing policy, storage, and evidence contracts. The capability registry reports implemented interfaces. This document reserves design boundaries for future modules and products.

## Shared contracts

| Boundary | Contract used today | Extension rule |
|---|---|---|
| Core service | Scoped operations in `src/service.kujo`, with central authorization, evidence publication, and activity logging | Admit new operations through the service. Derive vault, compartment, principal, and capability from trusted context. Publish related records and their audit event in one storage transaction. |
| Information model | Versioned [records and provenance](information-model.md) | Use stable IDs, immutable evidence bytes, and explicit lineage. Inherit the highest classification of the source, references, and compartment floor. Treat a digest as integrity evidence and use authenticated provenance to establish origin. |
| Storage and key access | [Vault format](vault-format.md), authenticated catalog and original objects, backup and recovery | Keep raw storage keys inside the vault boundary. Expose operations on authorized evidence handles. Account for staging, recovery, key rotation, checked migrations, and restored data before extending a persistent format. |
| User and API surfaces | [CLI](cli.md) and [local API](local-api.md) with separate allowlists | Discover only active capabilities. Add explicit routes, validate envelopes at admission, use structured errors, and migrate existing consumers through versioned contracts. |
| Workers and local tools | Bounded Office processing, Public-only approved Analyst requests, controlled terminal and foreground workflows | Give each invocation explicit inputs, deadlines, egress policy, output validation, and an attributable receipt. Treat worker output as untrusted. |
| Transfers | Courier signed recipient packages, scoped export, and Information Firewall | Keep destination, source scope, allowed bytes, and current policy bound to consent. Perform vault transaction checks before publishing results. Use purpose-specific identities across transfer protocols. |

## Product boundaries

| Product | Entry point or dependency |
|---|---|
| **Citadel Vault** | Package storage, policy, activity, and recovery as a local service or CLI. Preserve the same format and migration tests when extracting it from the workstation. |
| **Citadel Analyst** | Depend on scoped retrieval and versioned evidence references. Provider adapters consume minimum approved inputs and return structured citations or abstentions. |
| **Citadel Dossier** | Build on report templates, immutable revisions, scoped citations, review decisions, and approved exports. Keep content generation independent of release approval. |
| **Citadel Scrub** | Read through scoped originals. Run format-specific inspection and redaction in bounded workers and publish a separate derivative with source digest and verification receipt. |
| **Citadel Courier** | Use purpose-specific signing and recipient encryption, explicit reviews, and versioned transfer validation. The vault remains authoritative for import and export decisions. |
| **Citadel Relay** | Exchange encrypted, signed content and manifests using explicitly enrolled devices and selected compartments. Follow the [synchronization design](synchronization.md). |
| **Citadel Field** | Use a device identity, explicit compartment enrollment, and a minimized local cache with platform credential storage. Apply the same policy to offline reads and new notes. |
| **Citadel Station** | Compose vault, workstation, and optional modules within an appliance boundary. Operating-system installation, updates, backups, and credentials require independently verified deployment contracts. |
| **Citadel Key** | Introduce a versioned backend for secret wrapping, signing, and consent. Provide independently tested enrollment, rotation, loss recovery, and platform availability before making it a dependency. |
| **Citadel Bridge** | Admit each local or external integration through a named contract with scoped credentials, explicit permissions, and validated output. Treat imported material as untrusted evidence. |
| **Citadel SDK** | Publish documented processor, workflow, and connector envelopes after compatibility tests exist. Keep plugin permissions explicit and reject unsupported contract versions before invocation. |
| **Citadel Federation** | Build on verified Relay enrollment, distinct organizational identities, and scoped interoperable exchange. Each installation independently approves imports and retains its own activity trail. |
| **Citadel Organization** | Introduce authenticated role claims, least-privilege compartment access, and signed, versioned administrative policy. Use explicit migration and incident-recovery procedures before team rollout. |

Extract a shared package when its callers have a stable boundary and can verify compatibility against the same fixtures. A separate repository is justified when a product needs an independent security, dependency, or release lifecycle. Extensions use the workstation only after their normal operation, authorization, error behavior, and rollback or recovery have been verified.
