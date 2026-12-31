# Citadel 0.1.0 for Intel Mac

Citadel brings documents, notes and evidence into local vaults. Search your records, check excerpts against originals, organize work on a board and export reports. Saved conversations and citations remain readable. Live Analyst and its provider are excluded.

## Choose a download

- **Standard** includes the workstation and runtime.
- **OCR** includes everything in Standard plus local English image text recognition.

Both builds are unsigned and unnotarized. macOS may block launch. Keep system protections enabled. Testing covers Intel macOS 26.6.2 on the development Mac. Apple Silicon, clean disconnected installation, independent security review and assistive technology testing remain pending. Use synthetic data for evaluation. Keep original records and separate verified backups.

## Install

1. Download one DMG and SHA256SUMS. In the download folder, run `shasum -a 256 Citadel-0.1.0-macos-x86_64-ocr.dmg` or substitute the standard filename. Compare the result with the matching checksum before opening.
2. Quit any running copy of Citadel. If upgrading, verify your backup first. Open the DMG, copy the entire Citadel folder to a writable location and eject the image.
3. Open **Citadel.app** to use the normal data directory, or start the separate demo below.

## Try the demo

Double-click **Start-Demo.command** and keep Terminal open. Each run creates a fresh folder in your home directory, seeds two synthetic vaults, verifies a backup and enables offline mode. Unlock **Meridian calibration · synthetic** using the demo passphrase printed in Terminal. Use that passphrase only for sample data.

Compare the calibration log with the source table and instrument plate. Try a mission task on the board and review Activity. With the OCR edition, import a synthetic English image and compare the extracted text with the original.

Quit with Command-Q. The printed demo folder retains the samples and backup until you remove it.
