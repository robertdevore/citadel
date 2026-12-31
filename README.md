# CITADEL

**Intelligence without exposure.** A Kujo-powered, local-first research workstation whose vaults, records, evidence, and analysis remain under the operator’s control.

[Download Citadel 0.1.0 for Intel Mac](https://github.com/robertdevore/citadel/releases/tag/v0.1.0) · [Installation and demo](docs/release-0.1.0.md)

This unsigned release supports local evaluation with synthetic data. Choose Standard or OCR with English image recognition. Live Analyst is excluded. Apple Silicon, signing, notarization and independent review remain pending. [Release assessment](docs/release-assessment.md) · [Changelog](CHANGELOG.md)

## Run on the verified Intel Mac

Install Kujo **1.10.0**, a C compiler, and `pkg-config`. Make libsodium **1.0.21 or later**, libarchive **3.8.11 or later**, libcurl **7.85.0 or later**, and libyaml **0.2.5 or later** available through `pkg-config`. The build uses installed dependencies without downloads. To prepare the reviewed libsodium, libarchive, and XZ versions in a private directory, follow the [native dependency staging instructions](docs/installation.md#stage-native-dependencies).

```sh
./scripts/build
./citadel doctor
./citadel vault-create 'Research'
./citadel serve
```

Open the printed loopback URL and enter the separate listener access code under **Connect to Citadel**. Keep the access code local. The native terminal prompt disables echo. The workstation locks after five minutes without local interaction. Stop its listener with Ctrl+C. The default vault directory is `~/.citadel`. Set `CITADEL_HOME` to use a different private absolute directory.

To keep the listener running after the terminal exits, use `./citadel start --background`. Open the link it prints, enter the separate access code, and use `./citadel stop` with the same data directory when finished.

Use `./citadel lockdown --all` to lock the data root and revoke its listener credentials. Unlock each needed vault with `./citadel vault-unlock VAULT`, then restart the listener for a fresh link. Use `./citadel offline on` to disable Citadel’s model and public research network connections while keeping local vault operations available.

To explore a fictional two-vault environment, use a dedicated directory and keep the printed synthetic access details local.

```sh
demo_directory=$(mktemp -d)
CITADEL_HOME="$demo_directory" ./citadel --json demo
CITADEL_HOME="$demo_directory" ./citadel serve
```

## Reference

- [CLI, local API, policy and operator workflows](docs/operations.md)
- [Diagnostics and support bundles](docs/diagnostics.md)
- [CLI command groups, protected input, and exit status](docs/cli.md)
- [Local API v1 contract and event replay](docs/local-api.md)
- [Overwatch authenticated exchange](docs/overwatch.md)
- [Public-source research](docs/research.md)
- [Extension architecture](docs/extension-architecture.md) and [synchronization design](docs/synchronization.md)
- [Vault format and key architecture](docs/vault-format.md)
- [Threat model](docs/threat-model.md) and [plaintext exposure audit](docs/privacy-audit.md)
- [Kujo capability audit](docs/capability-audit.md)
- [Synthetic demo walkthrough](docs/demo.md)
- [Installation and packaging](docs/installation.md)
- [Verification, performance and release assessment](docs/release-assessment.md)
- [Requested deliverables and verification evidence](docs/deliverable-evidence.md)
- [Compatibility](docs/compatibility.md), [Kujo implementation report](docs/implementation-report.md), and [security assurance](docs/security-assurance.md)
- [Security reporting and recovery guidance](SECURITY.md)

There are no package-manager dependencies for the Kujo core. To upgrade from a development build, verify a backup first. New vaults use format v2. Existing v1 vaults remain readable and move to v2 on their first storage-key rotation. Uninstall by stopping Citadel and removing the checkout after saving required backups. Vault data remains in its separately selected directory.
