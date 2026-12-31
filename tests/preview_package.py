"""Check preview publication requirements against a built Intel app."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("preview", ROOT / "scripts/package-preview.py")
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


class PreviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.app = Path(directory.name) / "Citadel.app"
        subprocess.run(["/bin/cp", "-cRp", APP, self.app], check=True)
        self.manifest = self.app / "Contents/Resources/manifest.json"
        self.pin = preview.digest(self.manifest)

    def test_pin_and_coverage(self):
        receipt = preview.validate(self.app, self.pin)
        self.assertGreater(receipt["notices"], 1)
        with self.assertRaisesRegex(ValueError, "trusted"):
            preview.validate(self.app, "0" * 64)
        data = json.loads(self.manifest.read_bytes())
        del data["third_party_notices"]["kujo"]
        self.manifest.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "notice coverage"):
            preview.validate(self.app, preview.digest(self.manifest))

    def test_rehashed_stale_lockfile(self):
        data = json.loads(self.manifest.read_bytes())
        path = "Resources/Notices/kujo/Cargo.lock"
        lock = self.app / "Contents" / path
        lock.write_bytes(b"stale source lockfile")
        data["sha256"][path] = preview.digest(lock)
        self.manifest.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "Cargo.lock"):
            preview.validate(self.app, preview.digest(self.manifest))

    def test_source_and_mode_integrity(self):
        launcher = self.manifest.parent / "workstation/citadel"
        mode = launcher.stat().st_mode
        launcher.chmod(0o600)
        with self.assertRaisesRegex(ValueError, "permissions"):
            preview.validate(self.app, self.pin)
        launcher.chmod(mode)
        launcher.write_text("changed")
        with self.assertRaisesRegex(ValueError, "checksum"):
            preview.validate(self.app, self.pin)

    def test_preserve_existing_image(self):
        report = preview.validate(self.app, self.pin)
        name = f"Citadel-{preview.VERSION}-macos-x86_64-{report['variant']}.dmg"
        existing = self.app.parent / name
        existing.write_bytes(b"prior image")
        with self.assertRaises(FileExistsError):
            preview.package(self.app, self.pin, self.app.parent)
        self.assertEqual(existing.read_bytes(), b"prior image")


if __name__ == "__main__":
    APP = Path(sys.argv.pop(1)).absolute()
    unittest.main()
