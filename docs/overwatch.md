# Overwatch exchange

Citadel can receive authenticated `overwatch.citadel-exchange/v1` packets from Overwatch 0.1.0. The sender prepares an explicit local export for a selected source, time interval, and redaction profile. Citadel handles the exported packet offline and needs only the approved bytes and recipient key. Its vault and research workflows also operate independently.

## Review and import

Transfer the packet and its recipient-specific share key through approved local channels. Establish the expected SHA-256 digest independently. Supply the complete packet text in `source`, the reviewed digest in `expected_digest`, and the 64 lowercase hexadecimal characters in `share_key`. Use protected stdin for the vault credentials, compartment, packet, and key.

1. Run `citadel --json overwatch review --stdin`. The result shows the effective classification, verification metadata, aggregate preview, and whether the digest already exists in that compartment.
2. Confirm the recipient compartment and the scope of the copy. Run `citadel --json overwatch import --stdin` with the same packet and key, an operator-supplied `title`, and `authorized: true`.
3. Use the returned evidence ID to verify the exact preserved packet or open its aggregate preview. Registered records appear in Dossiers, Timeline, or Intelligence as appropriate.

The receiver checks the SHA-256 and HMAC before inspecting the payload. It enforces canonical JSON, approved kinds, exact fields, time ranges, row bounds, and measurement signatures. A valid MAC authenticates possession of the shared key. Establish sender custody and accuracy independently. Imports inherit the higher of the requested level, the selected compartment's floor, and Confidential.

## Preserved and registered records

| Sender kind | Citadel registration |
|---|---|
| `summary`, `reports`, `health` | An original packet and a searchable dossier with aggregate or historical coverage data. |
| `evidence` | The original authenticated packet and a dossier with primary and retained baseline measurements. |
| `findings` | The original, a dossier, and attributed findings referencing the packet. |
| `events` | The original, a dossier, and timeline events using the packet's observation times. |
| `assets` | The original, a dossier, and a category-based entity for the selected registration. |

One catalog publication registers the original and its related records. Duplicate payload digests return the current evidence ID within their compartment. Search indexes the aggregate projection. This text excludes the MAC, share key, and upstream linkage references. The encrypted original preserves the authenticated packet and its approved redaction profile.

For linked exports, `citadel --json overwatch evidence VAULT_ID COMPARTMENT_ID FINDING_ID` and the record inspector show signed evidence packets whose primary observation reference matches the finding. Matches use the recipient key identity and a locally derived compartment binding. Preserve the distinction between a matched source and a corroborated conclusion. Coarse exports omit those links.

The legacy `overwatch.environment-summary/v1` import remains available. It checks the reviewed digest and creates an evidence document. Shared-key authentication and automatic related-record registration apply to the signed format.

Use the sender's authorized redacted exports and the receiving vault's retention rules. Citadel has no live collection session with Overwatch. Optional scheduled imports and producer-to-recipient retention propagation remain open.
