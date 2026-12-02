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

The status reports process footprint and cumulative CPU time from the local host and Kujo runtime. Those counters apply to the process serving the request. They do not include the browser or an independent provider. Storage limits and usage describe the authenticated vault. Workflow counts describe the selected compartment. Backup status shows the latest recorded completion and its age in milliseconds. When the catalog has a matching completion event, diagnostics also counts subsequent activity events in the selected compartment. The count includes checks and other recorded activity. Verify the backup media separately before recovery.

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

External process telemetry, unattended health monitoring, and larger installation load tests remain release work.

## Worker admission and health

The installation admits one network worker by default and holds up to two waiting requests for 2,500 ms. Analyst execution, public research collection, and the optional provider probe share these limits across vaults and CLI processes in the same private data root. Workers perform the existing scope and Firewall checks after admission. Waiting is foreground and bounded. The queue holds no durable payload or credential.

Use `citadel --json workers status` to inspect counts of running and waiting leases. Use `citadel workers configure --stdin` with a protected request containing `confirmed: true` and a `limits` object. Its required fields are `concurrency` from 1 to 4, `queue_capacity` from 0 to 8, and `wait_ms` from 100 to 5,000. Changes require an idle worker pool and apply to subsequent admissions. File locks release when their owning process exits. Child transports have their own timeout and supervised cancellation. A sudden supervisor failure can leave an already launched transport alive until its timeout.

An operation returning `worker-busy` supplies `worker_queue_full` or `worker_queue_timeout`. Retry while the reviewed authorization remains current. An unadmitted Analyst request leaves the approval pending. An unadmitted research request leaves its source schedule and collection rate allowance intact. Lockdown or offline activation removes queued network authority. The pool admits waiting callers ahead of new immediate callers, without guaranteeing arrival order among waiters.

## Local observability integrations

After a scoped diagnostic check, run `./citadel --json diagnostics watchdog VAULT COMPARTMENT --confirm` to prepare a canonical Watchdog telemetry v2 batch. The operation emits JSON for review on stdout and opens no connection. The batch contains only fixed diagnostic states, a new correlation ID, and the export time. It excludes vault and compartment identifiers, private text, metrics, credentials, and provider data. If approved, submit the reviewed result object to the token-authenticated local Watchdog `/telemetry/v2/batches` endpoint. Reusing the same batch preserves its replay identity. [Watchdog](https://github.com/kujolang/watchdog)

Run `python3 scripts/verify-observability.py --watchdog-repo /absolute/path/to/watchdog --lens /absolute/path/to/lens` after building Citadel. Either option can run alone. The Watchdog check uses a disposable loopback receiver and checks authentication, persisted states, replay and content exclusion. The Lens check uses the installed browser bridge and a separate synthetic Citadel listener. It runs responsive locked-page checks and exercises unlock, diagnostics, and lock on desktop and mobile. The script removes its temporary credentials and browser artifacts and checks generated text artifacts for the synthetic credentials before cleanup. [Lens](https://github.com/kujolang/lens)
