# Local diagnostics and support

Open **Diagnostics** with an unlocked compartment to view catalog access, backup status, due workflows, process memory, and the recorded check count. Select **Run scoped checks** to verify the search index, check the selected compartment's original evidence, and authenticate the vault ledger. Citadel records the result in the encrypted compartment catalog and adds an activity event. The latest 16 check receipts remain available.

Use the CLI for machine-readable reports and the explicit provider probe.

```sh
./citadel --json diagnostics status VAULT COMPARTMENT
./citadel --json diagnostics check VAULT COMPARTMENT --confirm
./citadel --json diagnostics history VAULT COMPARTMENT
./citadel --json diagnostics provider VAULT COMPARTMENT --confirm
./citadel --json diagnostics support VAULT COMPARTMENT
```

The status reports process footprint and cumulative CPU time from the local host and Kujo runtime. Those counters apply to the process serving the request. They do not include the browser or an independent provider. Storage limits and usage describe the authenticated vault. Workflow counts describe the selected compartment, and backup status reports the most recent recorded successful backup. Separately verify that the backup can still be opened before using it for recovery.

The interactive evidence check covers up to 64 originals and 64 MiB in the selected compartment. The index and evidence checks share a four-second deadline checked between work units. Use the CLI for whole-vault validation or larger evidence selections. In a receipt, `unchecked` identifies work that was not verified. An `attention` result carries a stable code and may suggest a separate reviewed recovery operation. Diagnosing a failed check leaves the affected evidence and settings available for independent inspection.

The provider probe requires a Public compartment with the model policy enabled, an online Information Firewall, and explicit CLI confirmation. It asks only the configured local Ollama service for its model inventory. It sends no query, excerpt, record metadata, or credential to that service. The latest observation per compartment reports only the approved models it saw. A policy or protection change invalidates the previous observation. Diagnostics status and browser checks never start a model. [Ollama inventory endpoint](https://docs.ollama.com/api/tags)

Use the support command to generate a small shareable JSON summary. Its fields are limited to the schema, fixed runtime and transport labels, and the latest check states. It excludes raw exceptions, paths, credentials, titles, contents, IDs, timestamps, storage metrics, and provider model names. Review it before sharing and keep the full status and history in the private workspace. [Plaintext exposure audit](privacy-audit.md)

## Recovery actions

| Diagnostic code | Follow-up |
|---|---|
| `index_check_failed` | Verify the affected vault from the CLI. Rebuild the scoped index with explicit confirmation after confirming the originals are intact. |
| `evidence_check_failed` | Preserve the current vault and verify a known encrypted backup before choosing a recovery action. Restore to a separate private root. |
| `ledger_check_failed` | Preserve the vault and compare its authenticated history against a trusted external checkpoint and verified backup. |
| `index_interactive_limit` or `evidence_interactive_limit` | Use `citadel policy validate` for broader validation or `citadel vault verify` for evidence verification. |

Watchdog integration, a Lens verification lane, external process telemetry, and durable worker queue monitoring remain release work. Use the local verification and recovery commands for the supported development build.
