"""Focused Chromium verification of managed backup diagnosis and retry."""

from contextlib import closing
import http.client
import json
import os
import tempfile
import unittest
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

import workstation


class FocusedRecovery(workstation.WorkstationTests):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="recovery-ui-")
        self.addCleanup(self.tmp.cleanup)
        locations = tempfile.TemporaryDirectory(prefix="recovery-slots-")
        self.addCleanup(locations.cleanup)
        backup, rehearsal = [Path(locations.name) / name for name in ("backup", "rehearsal")]
        for location in (backup, rehearsal):
            location.mkdir(mode=0o700)
        self.start_listener(backup, rehearsal)

    def test_focused_recovery(self):
        access = {"passphrase": "synthetic recovery diagnostics browser password"}
        def call(operation, **fields):
            with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)) as connection:
                connection.request("POST", "/api/v1/operations", json.dumps({"operation": operation, **access, **fields}),
                                   {"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
                response = connection.getresponse()
                self.assertEqual(response.status, 200, operation)
                return json.loads(response.read())["result"]
        access["vault"] = call("vault-create", name="Synthetic diagnostics browser")["vault"]
        scope = call("compartment-create", name="Synthetic scope", classification=1)["id"]
        call("import-text", compartment=scope, title="Field card", source="A synthetic reading.")
        plan = call("workstation-backup-review", action="create")
        call("workstation-backup-run", **{key: plan[key] for key in ("action", "source_slot", "slot", "approval", "expires_ms", "max_bytes")}, confirmed=True)
        print("Seeded managed backup", flush=True)
        def is_operation(response, operation):
            return response.request.method == "POST" and response.request.post_data_json.get("operation") == operation
        executable = os.environ.get("CITADEL_CHROME_EXECUTABLE", str(workstation.CHROME))
        with sync_playwright() as manager:
            browser = manager.chromium.launch(executable_path=executable, headless=True, timeout=120000,
                                               args=["--disable-gpu"])
            page = browser.new_page(viewport={"width": 480, "height": 760})
            page.set_default_timeout(60000)
            with page.expect_response(lambda response: is_operation(response, "api-capabilities"), timeout=60000):
                page.goto(self.url, timeout=60000)
            expect(page.locator("#access")).not_to_have_attribute("inert", "", timeout=45000)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#passphrase").fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").evaluate("node => node.click()")
            expect(page.get_by_role("heading", name="Command Center", exact=True)).to_be_visible(timeout=45000)
            print("Unlocked browser fixture", flush=True)
            page.get_by_role("button", name="Modules", exact=True).evaluate("node => node.click()")
            page.get_by_role("button", name="Recovery", exact=True).evaluate("node => node.click()")
            page.get_by_text(plan["slot"] + " · Complete", exact=True).evaluate("node => node.click()")
            limit = page.get_by_role("spinbutton", name="Backup, verification, and rehearsal ciphertext limit in MiB (optional)")
            limit.fill("2")
            password = page.get_by_label("Backup passphrase (optional)", exact=True)
            password.fill("synthetic incorrect backup password")
            button = page.get_by_role("button", name="Verify backup", exact=True)
            with page.expect_response(lambda response: is_operation(response, "workstation-backup-diagnose"), timeout=60000) as captured:
                button.evaluate("node => node.click()")
            self.assertEqual(captured.value.json()["result"]["code"], "catalog_unverified")
            self.assertEqual(captured.value.request.post_data_json["max_bytes"], 2097152)
            heading = page.get_by_role("heading", name="Backup verification", exact=True)
            expect(heading).to_be_focused(timeout=45000)
            expect(password).to_have_value("")
            expect(page.get_by_text("Verification failed", exact=True)).to_be_visible()
            with page.expect_response(lambda response: is_operation(response, "workstation-backup-diagnose"), timeout=60000) as retried:
                button.evaluate("node => node.click()")
            self.assertTrue(retried.value.json()["result"]["verified"])
            expect(heading).to_be_focused(timeout=45000)
            expect(page.get_by_text("Verification failed", exact=True)).to_have_count(0)
            expect(page.get_by_text("Verified originals", exact=True)).to_be_visible()
            print("Chromium confirmed diagnostic failure, credential clearing, focus, and successful retry", flush=True)
            browser.close()

if __name__ == "__main__":
    unittest.main(defaultTest="FocusedRecovery.test_focused_recovery", verbosity=2)
