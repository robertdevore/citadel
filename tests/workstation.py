"""Local API tests and an optional interactive Chrome workstation smoke test."""
import base64
import fcntl
import http.client
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import tempfile
import time
import unittest

from integration import office_bundle, word_document

REPO = Path(__file__).resolve().parents[1]
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


class WorkstationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="citadel-web-")
        self.addCleanup(self.tmp.cleanup)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.authority = f"127.0.0.1:{self.port}"
        self.server = subprocess.Popen(
            [REPO / "citadel", "serve", str(self.port)], stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, env={
                **os.environ, "CITADEL_HOME": self.tmp.name,
                "CITADEL_IDLE_SECONDS": "300", "CITADEL_LOCK_ON_HIDDEN": "0",
            },
        )
        self.addCleanup(self.stop)
        ready, _, _ = select.select([self.server.stdout], [], [], 15)
        self.assertTrue(ready, "local listener did not announce its URL")
        self.url = self.server.stdout.readline().decode().strip()
        self.assertTrue(self.url.startswith(f"http://{self.authority}/#"))
        self.token = self.url.split("#")[1]
        for _ in range(30):
            try:
                self.assertEqual(self.get("/")[0], 200)
                return
            except OSError:
                time.sleep(0.1)
        self.fail("local listener did not bind")

    def stop(self):
        self.server.terminate()
        try:
            self.server.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            self.server.kill()
            self.server.communicate(timeout=5)

    def get(self, path):
        with http_connection(self.port) as connection:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()

    def post(self, body, **headers):
        with http_connection(self.port) as connection:
            connection.request("POST", "/api/v1/operations", json.dumps(body),
                               {"Content-Type": "application/json", **headers})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()

    def test_local_api_boundaries(self):
        bearer = {"Authorization": "Bearer " + self.token}
        self.assertEqual(self.get("/app.js")[0], 200)
        self.assertIn("text/css", header(self.get("/app.css")[1], "content-type"))
        self.assertEqual(self.post({"operation": "vault-list"})[0], 403)
        self.assertEqual(self.post({"operation": "vault-list"}, Host="example.invalid", **bearer)[0], 403)
        self.assertEqual(self.post({"operation": "vault-list"}, Origin="http://example.invalid", **bearer)[0], 403)
        self.assertEqual(self.post({"operation": "backup-create"}, **bearer)[0], 403)
        self.assertEqual(self.post({"operation": "import-file"}, **bearer)[0], 403)
        self.assertEqual(self.post({"operation": "automation-tick"}, **bearer)[0], 403)
        status, headers, content = self.post({"operation": "vault-list"}, **bearer)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(content)["result"], {"vaults": []})
        self.assertEqual(header(headers, "cache-control"), "no-store")
        self.assertIn("frame-ancestors 'none'", header(headers, "content-security-policy"))
        self.assertIsNone(header(headers, "access-control-allow-origin"))

    def test_offline_status_and_bootstrap_token_revocation(self):
        bearer = {"Authorization": "Bearer " + self.token}
        auth = {"passphrase": "synthetic vault lockdown passphrase"}
        status, _, body = self.post({"operation": "vault-create", "name": "Fixture", **auth}, **bearer)
        self.assertEqual(status, 200)
        auth["vault"] = json.loads(body)["result"]["vault"]
        status, _, body = self.post({"operation": "protection-status"}, **bearer)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["result"]["idle_seconds"], 300)
        self.assertEqual(self.post({"operation": "offline-set", "offline": True,
                                    "confirmed": True}, **bearer)[0], 403)

        def cli(args):
            return subprocess.run([REPO / "citadel", *args], check=True, capture_output=True, text=True,
                                  env={**os.environ, "CITADEL_HOME": self.tmp.name})

        cli(["offline", "on"])
        status, _, body = self.post({"operation": "protection-status"}, **bearer)
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["result"]["offline"])
        lock = {"operation": "vault-lockdown", "confirmed": True, **auth}
        self.assertEqual(self.post({**lock, "passphrase": "bad synthetic passphrase"}, **bearer)[0], 400)
        self.assertEqual(self.post({"operation": "vault-list"}, **bearer)[0], 200)
        with (Path(self.tmp.name) / ".api-request.lock").open("r+b") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.post({"operation": "vault-list"}, **bearer)[0], 429)
            self.assertEqual(self.post({"operation": "protection-status"}, **bearer)[0], 200)
            status, _, body = self.post(lock, **bearer)
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["result"]["locked"])
        self.assertEqual(self.post({"operation": "vault-list"}, **bearer)[0], 403)
        self.assertEqual(self.post({"operation": "vault-unlock", "confirmed": True, **auth}, **bearer)[0], 403)

    def test_selected_file_is_scoped_and_validated(self):
        bearer = {"Authorization": "Bearer " + self.token}
        auth = {"passphrase": "browser synthetic upload passphrase"}
        status, _, body = self.post({"operation": "vault-create", "name": "Fixture", **auth}, **bearer)
        self.assertEqual(status, 200)
        auth["vault"] = json.loads(body)["result"]["vault"]
        status, _, body = self.post({"operation": "compartment-create", "name": "Scope", **auth}, **bearer)
        self.assertEqual(status, 200)
        auth["compartment"] = json.loads(body)["result"]["id"]
        data = office_bundle("docx", [("word/document.xml", word_document("Verified upload"))])
        payload = {"operation": "import-selected-file", "title": "Selected fixture", **auth,
                   "filename": "file.docx", "source": base64.b64encode(data).decode()}
        self.assertEqual(self.post(payload)[0], 403)
        self.assertEqual(self.post({**payload, "filename": "../file.docx"}, **bearer)[0], 400)
        self.assertEqual(self.post({**payload, "filename": "sub\\file.docx"}, **bearer)[0], 400)
        self.assertEqual(self.post({**payload, "source": "invalid payload"}, **bearer)[0], 400)
        oversized = base64.b64encode(b"z" * (262144 + 1)).decode()
        self.assertEqual(self.post({**payload, "source": oversized}, **bearer)[0], 400)
        status, _, body = self.post(payload, **bearer)
        self.assertEqual(status, 200)
        record = json.loads(body)["result"]
        self.assertEqual(record["details"]["acquisition"], "selected-file")
        self.assertEqual(record["details"]["extraction"], "ooxml-docx/v1")
        status, _, body = self.post({"operation": "inspect", "id": record["id"], **auth}, **bearer)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["result"]["body"], "Verified upload")

    def test_terminal_rejects_shell_backup_and_cross_surface_approval(self):
        bearer = {"Authorization": "Bearer " + self.token}
        auth = {"passphrase": "synthetic terminal access passphrase"}

        def result(operation, **fields):
            status, _, body = self.post({"operation": operation, **auth, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        auth["vault"] = result("vault-create", name="Fixture")["vault"]
        auth["compartment"] = result("compartment-create", name="Scope")["id"]
        commands = {item["id"] for item in result("terminal-commands")["commands"]}
        self.assertIn("diagnostics", commands)
        self.assertNotIn("backup-create", commands)
        for action in ("shell", "backup-create", "import-file"):
            self.assertEqual(self.post({"operation": "terminal-plan", "action": action,
                                       "surface": "cli", **auth}, **bearer)[0], 400)
        plan = result("terminal-plan", action="diagnostics")
        run = {"operation": "terminal-run", "action": "diagnostics", "confirmed": True,
               "plan_id": plan["id"], "plan_sha256": plan["sha256"], **auth}
        cli = subprocess.run([REPO / "citadel", "request"], text=True, capture_output=True,
                             input=json.dumps(run) + "\n", env={**os.environ, "CITADEL_HOME": self.tmp.name})
        self.assertEqual(cli.returncode, 1)
        self.assertFalse(json.loads(cli.stdout)["ok"])

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        other = subprocess.Popen([REPO / "citadel", "serve", str(port)], stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, env={**os.environ, "CITADEL_HOME": self.tmp.name})
        try:
            self.assertTrue(select.select([other.stdout], [], [], 15)[0])
            other_token = other.stdout.readline().decode().strip().split("#")[1]
            for attempt in range(20):
                try:
                    with http_connection(port) as connection:
                        connection.request("POST", "/api/v1/operations", json.dumps(run),
                                           {"Content-Type": "application/json", "Authorization": "Bearer " + other_token})
                        denied = connection.getresponse()
                        self.assertEqual(denied.status, 400, denied.read())
                    break
                except ConnectionRefusedError:
                    if attempt == 19:
                        raise
                    time.sleep(0.05)
        finally:
            other.terminate()
            try:
                other.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                other.kill()
                other.communicate(timeout=5)

        status, _, body = self.post(run, **bearer)
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["result"]["status"], "completed")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_create_import_search_and_lock(self):
        from playwright.sync_api import expect, sync_playwright

        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 820})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(self.url)
            page.locator("summary").filter(has_text="Create vault").click()
            page.get_by_label("Vault name").fill("Synthetic Meridian Vault")
            page.locator("#new-passphrase").fill("browser fixture passphrase")
            page.get_by_label("Confirm passphrase").fill("browser fixture passphrase")
            page.get_by_role("button", name="Create vault").click()
            expect(page.locator("#lock-state")).to_have_text("UNLOCKED")
            page.get_by_text("Create compartment", exact=True).click()
            page.get_by_label("Name", exact=True).fill("Research")
            page.get_by_role("button", name="Add compartment").click()
            expect(page.locator("#compartment option")).to_have_text("Research")
            page.get_by_role("button", name="Import text").click()
            page.get_by_label("Title", exact=True).fill("Meridian calibration")
            page.get_by_label("Text", exact=True).fill("The synthetic instrument measured 42 units.")
            page.get_by_role("button", name="Save", exact=True).click()
            expect(page.get_by_role("button", name="Meridian calibration")).to_be_visible()
            page.get_by_role("searchbox").fill("42 units")
            page.get_by_role("button", name="Search", exact=True).click()
            expect(page.get_by_text("The synthetic instrument measured 42 units.")).to_be_visible()
            expect(page.locator("mark").first).to_have_text("42 units")
            page.get_by_role("button", name="Meridian calibration").click()
            expect(page.get_by_role("button", name="Verify original")).to_be_visible()
            page.get_by_role("button", name="Verify original").click()
            expect(page.get_by_role("status")).to_have_text("Original verified.")
            page.get_by_role("button", name="Import file", exact=True).click()
            office = office_bundle("docx", [("word/document.xml", word_document("Extracted upload marker"))])
            page.locator("#document-file").set_input_files({
                "name": "Report.docx",
                "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "buffer": office,
            })
            expect(page.get_by_label("Title", exact=True)).to_have_value("Report.docx")
            page.get_by_role("button", name="Save", exact=True).click()
            imported = page.get_by_role("button", name="Report.docx", exact=True)
            expect(imported).to_be_visible()
            imported.click()
            expect(page.get_by_text("Extracted upload marker", exact=True)).to_be_visible()
            page.get_by_text("Source parts", exact=True).click()
            expect(page.get_by_text("word/document.xml", exact=True)).to_be_visible()
            waiting = []
            def hold_search(route):
                if route.request.post_data_json["operation"] == "search":
                    waiting.append(route)
                else:
                    route.continue_()
            page.route("**/api/v1/operations", hold_search)
            page.get_by_label("Search mode").select_option("phrase")
            page.get_by_role("searchbox").fill("upload marker")
            page.get_by_role("button", name="Search", exact=True).click()
            cancel = page.get_by_role("button", name="Cancel search")
            expect(cancel).to_be_visible()
            cancel.click()
            expect(cancel).to_be_hidden()
            self.assertEqual(len(waiting), 1)
            waiting[0].abort("aborted")
            page.unroute("**/api/v1/operations", hold_search)
            with page.expect_response(lambda response: response.url.endswith("/api/v1/operations") and
                                      response.request.post_data_json["operation"] == "search") as search:
                page.get_by_role("button", name="Search", exact=True).click()
            self.assertEqual(search.value.status, 200, search.value.text())
            expect(page.locator("mark").first).to_have_text("upload marker")
            page.get_by_role("button", name="Terminal", exact=True).click()
            page.get_by_label("Command", exact=True).select_option("search")
            page.get_by_label("Proposal source").select_option("agent-proposal")
            page.get_by_label("Search query").fill("upload marker")
            page.get_by_role("button", name="Review command", exact=True).click()
            expect(page.get_by_text("Agent proposal · operator approval required", exact=True)).to_be_visible()
            expect(page.get_by_text("records.read", exact=True)).to_be_visible()
            expect(page.get_by_text("Disabled", exact=True)).to_be_visible()
            page.get_by_role("button", name="Run approved command").click()
            expect(page.get_by_text("completed · Exit result 0", exact=True)).to_be_visible()
            expect(page.locator(".terminal-result > pre")).to_contain_text("Extracted upload marker")
            page.get_by_text("Signed evidence receipt", exact=True).click()
            expect(page.locator(".terminal-result details pre")).to_contain_text('"signature"')
            page.get_by_label("Command", exact=True).select_option("import-selected-file")
            page.get_by_label("Proposal source").select_option("operator")
            page.locator(".terminal").get_by_label("Title", exact=True).fill("Terminal selected document")
            page.get_by_label("Document file", exact=True).set_input_files({"name": "Terminal.docx",
                "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "buffer": office})
            page.get_by_role("button", name="Review command", exact=True).click()
            page.get_by_text("Reviewed arguments", exact=True).click()
            expect(page.locator(".terminal-review details pre")).to_contain_text("Terminal.docx")
            page.get_by_role("button", name="Run approved command").click()
            expect(page.locator(".terminal-result > pre")).to_contain_text("ooxml-docx/v1")
            page.get_by_role("button", name="Lock", exact=True).click()
            expect(page.locator("#lock-state")).to_have_text("LOCKED")
            expect(page.get_by_text("The synthetic instrument measured 42 units.")).to_have_count(0)
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill("browser fixture passphrase")
            page.get_by_role("button", name="Unlock vault", exact=True).click()
            expect(page.locator("#lock-state")).to_have_text("UNLOCKED")
            page.evaluate("""() => {
                const clock = Date.now;
                Date.now = () => clock() + 301000;
                try { window.dispatchEvent(new Event("focus")); }
                finally { Date.now = clock; }
            }""")
            expect(page.locator("#lock-state")).to_have_text("LOCKED")
            expect(page.locator("#results")).to_be_empty()
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill("browser fixture passphrase")
            page.get_by_role("button", name="Unlock vault", exact=True).click()
            expect(page.locator("#lock-state")).to_have_text("UNLOCKED")
            page.get_by_role("button", name="Lock down vault", exact=True).click()
            expect(page.locator("#lock-state")).to_have_text("LOCKED")
            expect(page.get_by_role("status")).to_contain_text("Vault locked down")
            expect(page.get_by_role("button", name="Unlock vault", exact=True)).to_be_disabled()
            self.assertNotIn("#", page.url)
            self.assertEqual(errors, [])
            browser.close()


def header(headers, key):
    return next((value for name, value in headers.items() if name.lower() == key), None)


class http_connection(http.client.HTTPConnection):
    def __init__(self, port):
        super().__init__("127.0.0.1", port, timeout=8)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
