# Citadel CLI

Use `citadel --help` for available groups and `citadel help GROUP` for command arguments. `citadel --json help GROUP` returns the same command descriptors in JSON. Named commands cover vaults, compartments, documents, search, the notebook, evidence, Analyst, intelligence, the graph and timeline, dossiers, missions, policy, the firewall, activity, workflows, Courier, public research, backups, and keys.

## Lifecycle

- `citadel init` prepares the private data directory. It uses `CITADEL_HOME` or the default `~/.citadel`.
- `citadel version` prints the application and required runtime versions. `citadel doctor` retains its JSON capability report. `citadel --human doctor` prints a short build summary.
- `citadel status` reports the Information Firewall and default vault protection state.
- `citadel start [PORT]` runs the loopback listener in the foreground. It prints the workstation URL and a separate listener access code. Enter the code in the workstation's connection form. Use Ctrl+C in the launching terminal to stop it. Prefix the command with `--json` for a readiness envelope containing `result.url` and `result.access_code`.
- `citadel start --managed [PORT]` also lets you run `citadel stop` from a second terminal with the same `CITADEL_HOME`. Each data directory supports one managed listener and must fit the macOS Unix socket path limit. `citadel --json stop` reports whether it stopped a listener in `result.stopped`.
- `citadel start --background [PORT]` detaches a managed listener and returns its workstation URL and access code after loopback startup succeeds. Keep the access code private. Run `citadel stop` with the same `CITADEL_HOME` to stop it.

The JSON doctor report includes `platform_capabilities`. It lists the native binary architecture, built-in security facilities and document processors, Citadel's credential storage support, and configured provider types. It checks whether the optional OCR worker is executable. Provider and model readiness use separate diagnostics. The architecture value identifies the app binary, and the compatibility matrix tracks platform verification. [Platform compatibility](compatibility.md)

## Commands and output

Named commands default to concise human output. For protected record contents, identifiers, source metadata, and receipts, explicitly prefix the command with `--json`. Some commands require that flag because their results are needed for the next approved operation. Legacy flat commands, `citadel request`, `citadel analyst-request`, and the existing backup commands retain their JSON defaults. Prefix those with `--human` to suppress operation data. The unflagged `citadel help` retains its JSON usage list.

Interactive commands accept the required IDs or arguments and read the vault passphrase through the native terminal prompt with echo disabled. New vault creation prompts twice. Here are several read and management forms using placeholder IDs.

```sh
citadel --json vault list
citadel --json documents list VAULT_ID COMPARTMENT_ID
citadel --json policy inspect VAULT_ID COMPARTMENT_ID
citadel activity verify VAULT_ID
citadel compartment lock VAULT_ID COMPARTMENT_ID --confirm
```

For noninteractive use, supply `--stdin` in place of all positional arguments and send a single JSON object through a protected input producer. Close stdin after the request. The command provides its operation and fixed fields. An explicit conflicting operation or fixed field is rejected. For example, the `documents list` command always lists documents. Supported operation fields such as `offset` and `limit` remain available on stdin. Choose `--json` for scripts consuming the result. Keep passphrases away from process arguments, environment variables, shell history and logs.

Commands listed with `--confirm` require explicit confirmation before an interactive prompt. In protected input mode, use `"confirmed": true` in the object. Commands marked `--stdin` in help require that input path. Key rotation, reviewed deletion, Courier and report export, report review, and model execution preserve the underlying policy and approval requirements.

Analyst providers and models show the configured allowlist without contacting the provider. Use `citadel --json analyst propose --stdin` to review a request and `citadel --json analyst query --stdin` for the matching approval. `citadel request` keeps the existing separate `analyst-request` approval entry point. Policy simulation evaluates the classification floor and destination rules without issuing an authorization. Use the existing firewall and Courier workflows for approved external transfers.

For a workstation review, run `citadel --json analyst run-reviewed VAULT COMPARTMENT ID --confirm`. Use the vault root that served the workstation. The command reads the passphrase from the terminal, verifies the stored reviewed context, and returns the selected citations or abstention as JSON.

`citadel --json analyst performance VAULT COMPARTMENT` lists completed runs for that compartment. Approval results also carry `performance`, with elapsed milliseconds plus any available provider counts and nanosecond timing stages.

`citadel help conversations` lists the named conversation commands. Use `conversations export-plan --stdin` with the saved version `id` and destination `local-stdout` to review the JSON transcript. Complete it through `conversations export --stdin` using the approval ID, matching destination and digest, and `confirmed: true`. The approved snapshot includes ordered turns, source references, and the reset marker.

To enable public document collection from a separate Public compartment, review the URL and schedule through the Information Firewall. [Public-source research](research.md)

Use `citadel --json mission list VAULT COMPARTMENT` for current mission IDs and `citadel --json mission read VAULT COMPARTMENT ID` for plans, tasks and history. Send `mission update --stdin` with explicit JSON output and the current revision ID to edit a plan, task or lifecycle state. The protected request uses the same fields as the [local mission API](local-api.md#missions).

## Exit status

| Code | Meaning |
|---|---|
| 0 | Completed successfully. |
| 1 | The service could not complete or verify the operation. |
| 2 | Invalid command syntax, missing explicit confirmation flag, or a missing required output mode. |
| 3 | Protected input was missing, invalid, or unavailable. |

Named JSON errors include a stable `code` and a readable `error`. Existing flat commands can also return code 1 for argument or prompt failures. See the [operator reference](operations.md) for operation-specific fields and approvals.
