# Synthetic workstation demonstration

Create a dedicated private directory for fictional data and keep the browser on the loopback address printed by the launcher.

```sh
./scripts/build
demo_directory=$(mktemp -d)
demo_backups=$(mktemp -d)
export CITADEL_HOME="$demo_directory"
./citadel --json demo --backup-to "$demo_backups"
./citadel start
```

The demo command returns its fictional passphrase, the two vault identifiers, and a reference to a pending Firewall authorization. With `--backup-to`, it also writes an encrypted snapshot of the Meridian vault and returns an authenticated `backup_verification` receipt. Supply an existing owner-only directory separate from `CITADEL_HOME`. Omit `--backup-to` to seed just the vaults. Open the printed loopback URL and enter the separate listener access code. Keep the access code private. For a manual setup exercise, choose a different empty data root and use the [installation and CLI procedures](installation.md).

1. Unlock **Meridian calibration · synthetic** and select **Meridian lab**. Search for “calibration,” open the log and dispatch sheet, and compare the 42- and 51-unit readings. Inspect an original and verify its digest. Import a small fictional follow-up note as a separate source if you want to exercise intake.
2. Open Graph and Timeline. Follow the lab's relationship to the calibration project and the dated calibration event to its source. In the Intelligence workspace, inspect the related claim, finding, hypothesis, and gap. The two readings are operator-labeled as conflicting and the original printout remains missing.
3. Open **Reconcile conflicting readings** under Missions. Generate a new mission briefing and compare it with **Calibration evidence review**. Inspect **Meridian daily intelligence · synthetic** for cited records, disagreement, and the open gap.
4. In Firewall, preview a local export authorization. Attempt to complete an export without the exact authorization to see rejection. Then review a fresh payload and destination and verify how the decision appears in Activity. Use the [Courier procedure](operations.md) to review an explicit selection and produce an encrypted package for local import into the separate transport archive.
5. Switch to **Public training material** for the fictional bulletin. Open **Citation walkthrough · scripted example** in Analyst, then use **Open source** in its operator turn to inspect the bulletin. To exercise live selection, opt in with the [local-only Analyst workflow](operations.md), ask what the calibration exercise used, review the exact Public payload, and compare the returned excerpt with the original. The demo does not enable a model automatically.
6. Open **Review** to inspect the imported fictional Overwatch measurement summary. Check Diagnostics for the last recorded backup and Activity for the completion event. Run `./citadel backup verify VAULT "$demo_backups"` with the first vault identifier and the fictional passphrase. Compare the snapshot identifier and ciphertext size with `backup_verification`. If you skipped the seeded backup, use the [backup commands](cli.md) to create one first.
7. Lock the workstation and confirm protected records disappear from the view.

All records and measurements are fictional. The scripted conversation represents an operator-entered walkthrough.

The Chromium release check verifies the two-vault seed, refuses a second seed in the same directory, and opens the fictional bulletin from its saved conversation. The backup check confirms that the demo creates an encrypted snapshot, a separate CLI verification reproduces its receipt, and the workstation records the matching snapshot. [Demonstration verification receipt](../artifacts/source-install-verification.json)
