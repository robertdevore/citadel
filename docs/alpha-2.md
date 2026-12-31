# Citadel 0.1.0-alpha.2

Private test build for Intel macOS 26.6.2. Use synthetic data only. The standard DMG includes the runtime. The OCR DMG adds an English text recognition worker. Choose one and quit other Citadel instances first.

## Start a test

1. Run `shasum -a 256 -c SHA256SUMS` in the folder containing both DMGs and the supplied checksums. If you received one DMG, compare its `shasum -a 256` output with the matching entry.
2. Open the disk image and copy the Citadel Test folder into a writable location. Eject the image. Keep the files together. The app is unsigned and unnotarized. If macOS blocks it, report that result and leave system protections enabled.
3. Double-click **Start-Demo.command**. It creates a fresh private folder under your home directory, prints its location, seeds two vaults, verifies a backup and turns on offline mode. Keep Terminal open. Opening Citadel.app directly uses your normal Citadel data directory.
4. Unlock **Meridian calibration · synthetic** with the passphrase shown in Terminal. This shared demo passphrase is for sample records only. Leave live Analyst disabled.

## What to check

- Find the calibration log. Compare 42 and 51 units against the source table and the instrument plate. Inspect the earlier revision.
- Open the board, change a mission task and check Activity. Follow the saved Analyst citation under Public training material. This example is scripted.
- Check the backup in Diagnostics. Lock the workstation and confirm that the records disappear. Quit with Command-Q.
- With the OCR build, try local recognition on a synthetic English image and compare the text to the original.

Each launch from the script starts a new test. The printed folder retains its vaults, backup and receipt. Remove that specific test folder after quitting when you no longer need it. Report the DMG name, macOS version, steps, expected behavior and observed result. Omit access codes, receipts and vault contents.

Independent security review, live model quality, signing, notarization, clean disconnected installation and Apple Silicon qualification remain open. This build has no production approval.
