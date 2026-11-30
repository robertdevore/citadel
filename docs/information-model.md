# Citadel information model v1

The shared `citadel-information/v1` envelope exposes the objects already owned by the vault, intelligence, workflow, exchange, and backup modules. It is a read contract over the encrypted catalog and verified receipts. [Envelope schema](../specs/citadel-information-v1.schema.json)

## Access

Run `./citadel model-schema` to list types and common fields without opening a vault. Use `./citadel request` on protected stdin for credentialed reads.

| Operation | Selection |
|---|---|
| `model-read` | Supply `type` and the exact stored version `id` for a record. Specify the vault and, for compartment objects, an unlocked `compartment`. Vault reads can omit `id`. Compartment and policy reads default to the selected compartment ID. |
| `model-list` | Lists one record type in a compartment, in opaque-ID order, with `offset` and a `limit` of 1–50. The result omits bodies and details. Revisions appear as individual items. |
| `courier-bundle-review` | Set `include_model: true` for an `export-package` envelope after normal sender and manifest checks. |
| `backup-verify`, `backup-health`, `backup-restore`, `backup-rehearse` | Set `include_model: true` for a `backup` envelope after normal backup authentication. |

Record types include documents, entities, claims, relationships, events, findings, hypotheses, intelligence gaps (`gap`), notes, conversations, dossiers, and missions. Administrative types include vaults, compartments, policies, authorizations, workflows, and activity records. An activity ID is its authenticated ledger sequence and can be read only through its own compartment. The workflow projection reports stored configuration, while the scheduler evaluates current admission. A legacy backup can have a null snapshot ID because its original format did not issue one.

## Identity, scope, and lineage

The tuple of vault, compartment where applicable, type, and ID identifies an object. A document’s `artifact`, `source`, and `evidence` views use the same document ID in distinct type namespaces. Revisions retain the stored immutable version IDs. `revision.stable_id` is the first record’s ID. `previous_version_id` identifies the preceding version and `ordinal` gives its lineage position. A policy exposes its current ordinal without manufacturing historical version IDs.

Record `created_ms` refers to the first version and `modified_ms` to the selected version. Vault and compartment timestamps describe their own metadata. Metadata absent from a supported legacy catalog stays null. `access_policy` and `retention_policy` reflect the current compartment policy. `classification` identifies the object’s recorded level. An incoming package’s level is the sender’s declared level, while the target policy and review show the effective import floor.

## Provenance and integrity

Original artifact views carry byte counts and digests. Document bodies and evidence metadata describe the derived representation. The evidence view labels its receipt as recorded and identifies `evidence-verify` as the operation that checks the current original. Claims, findings, hypotheses, gaps, and deterministic mission dossiers are interpretations. New operator assertions and imports carry application-assigned provenance. Legacy records with no provenance are labeled `legacy-unspecified`. Free-form record details cannot assign a trusted origin.

Notes created with `document-annotate` have `operator-document-annotation` provenance and reference a single immutable document version. When the operator selects a text range, the record carries the server-derived quote and SHA-256 in `details.annotation`.

Generated dossiers carry `deterministic-intelligence-report` provenance and scoped report data in `details.report`. Review status lives alongside the immutable record. Approved Analyst excerpt notes carry `analyst-report-draft` provenance.

Imported Overwatch evidence carries `overwatch-import` provenance and the source payload digest. Signed imports also carry the format, key identity, and packet kind. Automatically registered findings, events, entities, and dossiers carry `overwatch-projection` provenance and cite their original evidence document.

Record SHA-256 covers the stored record at projection time. Key rotation and policy updates can change that catalog digest; the immutable version ID and original-byte digest remain the relevant continuity references. Activity HMACs, Courier manifest digests, and backup ledger heads retain the semantics of their owning interfaces. Authorization and workflow projections omit credentials, internal capability state, and plaintext previews.
