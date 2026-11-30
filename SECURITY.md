# Security

Use synthetic data in the current development milestone. Sensitive use awaits independent review of key custody, protection against rollback, application and worker isolation, crash behavior, and plaintext leakage. [Threat model](docs/threat-model.md), [plaintext exposure audit](docs/privacy-audit.md)

Report security issues privately to the repository owner. Include the Citadel commit, Kujo version, platform, affected operation, and a synthetic reproduction. Keep passwords, recovery tokens, API tokens, vault contents, and genuine evidence out of reports.

If the original has been exported or a recovery credential has been exposed, assume independent copies can persist. Rewrapping changes the active password wrapper. Prior backups remain unlockable with their original credentials. A signed checkpoint kept outside the vault is required to detect whole-vault rollback when verifying a current copy. Verify the checkpoint against a separately trusted public key.
