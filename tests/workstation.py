"""Local API tests and an optional interactive Chrome workstation smoke test."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
import fcntl
import hashlib
import http.client
import http.server
from io import StringIO
import json
import os
from pathlib import Path
import select
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zlib

from integration import (
    jpeg_scan_pdf, mail_fixture, markup_datasets, movie_fixture, office_bundle, saved_page_archive, saved_page_fixture,
    source_citation_fixtures, structured_fixtures, synthetic_pdf, wave_fixture, word_document, zip_bundle,
)

REPO = Path(__file__).resolve().parents[1]
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
BROWSER_ASSERTION_MS = 15000


def operation_response(page, operation):
    return page.expect_response(lambda response: response.url.endswith("/api/v1/operations")
                                and response.request.method == "POST"
                                and response.request.post_data_json.get("operation") == operation,
                                timeout=BROWSER_ASSERTION_MS)


def raster_fixture(width=48, height=28):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    pixels = bytes([0] + [30, 130, 95] * width) * height
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def convert_raster(directory, image_format):
    original = Path(directory) / "synthetic.png"
    converted = Path(directory) / ("synthetic." + image_format)
    original.write_bytes(raster_fixture())
    subprocess.run(["/usr/bin/sips", "-s", "format", image_format, str(original),
                    "--out", str(converted)], check=True, capture_output=True)
    return converted.read_bytes()


def tiff_fixture(pages=((12, 8, 25), (8, 12, 190))):
    image = bytearray(b"II*\x00\x08\x00\x00\x00")
    for index, (width, height, shade) in enumerate(pages):
        pixels = bytes([shade]) * (width * height)
        entries = [(256, 4, width), (257, 4, height), (258, 3, 8), (259, 3, 1), (262, 3, 1),
                   (277, 3, 1), (278, 4, height), (279, 4, len(pixels))]
        strip = len(image) + 2 + (len(entries) + 1) * 12 + 4
        entries.insert(5, (273, 4, strip))
        image.extend(struct.pack("<H", len(entries)))
        for tag, kind, value in entries:
            image.extend(struct.pack("<HHII", tag, kind, 1, value))
        image.extend(struct.pack("<I", strip + len(pixels) if index + 1 < len(pages) else 0))
        image.extend(pixels)
    return bytes(image)


def gif_fixture(width=12, height=8):
    def frame(left, top, columns, rows, color, disposal, centiseconds):
        # Clear the LZW table before each pixel so every code is three bits.
        codes = [4, color] * (columns * rows) + [5]
        packed = sum(code << (3 * index) for index, code in enumerate(codes))
        pixels = packed.to_bytes((3 * len(codes) + 7) // 8, "little")
        control = b"\x21\xf9\x04" + struct.pack("<BHBB", disposal << 2, centiseconds, 0, 0)
        descriptor = b"," + struct.pack("<HHHHB", left, top, columns, rows, 0)
        return control + descriptor + b"\x02" + bytes([len(pixels)]) + pixels + b"\x00"

    palette = bytes([255, 0, 0, 0, 0, 255, 0, 255, 0, 0, 0, 0])
    return (b"GIF89a" + struct.pack("<HHBBB", width, height, 0x81, 0, 0) + palette
            + frame(0, 0, 12, 8, 0, 1, 40)
            + frame(6, 2, 4, 4, 1, 3, 60)
            + frame(2, 1, 3, 3, 2, 1, 6) + b";")


def start_gif_and_activate(page, button, target):
    page.evaluate("""([button, target]) => {
        button.click();
        if (!activeGifPlayback) throw new Error('GIF playback did not start');
        target.click();
    }""", [button, target.element_handle()])


def check_gif_playback(page, inspector, next_document):
    from playwright.sync_api import expect

    status = inspector.get_by_role("status")
    play = inspector.get_by_role("button", name="Play GIF once")
    button = play.element_handle()
    status.evaluate("""status => {
        window.gifFrameSequence = [];
        const observer = new MutationObserver(() => {
            window.gifFrameSequence.push(status.textContent);
            if (status.textContent === 'Frame 3 of 3') observer.disconnect();
        });
        observer.observe(status, {childList: true});
    }""")
    play.press("Enter")
    expect(status).to_have_text("Frame 3 of 3", timeout=15000)
    expect(play).to_be_visible()
    assert page.evaluate("window.gifFrameSequence") == ["Frame 1 of 3", "Frame 2 of 3", "Frame 3 of 3"]
    canvas = inspector.get_by_role("img", name="GIF frame 3", exact=True)
    assert canvas.evaluate("""node => [[0, 0], [7, 3], [3, 2]].map(([x, y]) =>
        Array.from(node.getContext('2d').getImageData(x, y, 1, 1).data))""") == [
        [255, 0, 0, 255], [255, 0, 0, 255], [0, 255, 0, 255],
    ]

    status.evaluate("""(status, button) => {
        const stopAtFirstFrame = new MutationObserver(() => {
            if (status.textContent !== 'Frame 1 of 3') return;
            stopAtFirstFrame.disconnect();
            button.click();
        });
        stopAtFirstFrame.observe(status, {childList: true});
    }""", button)
    play.press("Enter")
    expect(status).to_have_text("Frame 1 of 3", timeout=15000)
    expect(play).to_be_visible()
    page.evaluate("""async () => {
        let timer;
        try {
            await Promise.race([waitForGifPreview(), new Promise((_, reject) => {
                timer = setTimeout(() => reject(new Error('Previous GIF request did not settle')), 15000);
            })]);
        } finally {
            clearTimeout(timer);
        }
    }""")
    target_title = next_document.inner_text()
    start_gif_and_activate(page, button, next_document)
    expect(inspector.get_by_role("heading", name=target_title, exact=True)).to_be_visible(timeout=15000)
    expect(inspector.get_by_role("button", name="Stop GIF playback")).to_have_count(0)
    assert page.evaluate("activeGifPlayback === undefined")


class WorkstationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if any(os.environ.get(flag) == "1" for flag in ("CITADEL_BROWSER_TEST", "CITADEL_WEBKIT_TEST")):
            from playwright.sync_api import expect

            # One browser action can make several authenticated calls before rendering.
            expect.set_options(timeout=BROWSER_ASSERTION_MS)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="citadel-web-")
        self.addCleanup(self.tmp.cleanup)
        self.start_listener()

    def start_listener(self, backup_home="", rehearsal_home=""):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.authority = f"127.0.0.1:{self.port}"
        self.server = subprocess.Popen(
            [REPO / "citadel", "--json", "serve", str(self.port)], stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, env={
                **os.environ, "CITADEL_HOME": self.tmp.name,
                "CITADEL_IDLE_SECONDS": "300", "CITADEL_LOCK_ON_HIDDEN": "0",
                "CITADEL_WORKSTATION_BACKUP_HOME": str(backup_home),
                "CITADEL_WORKSTATION_REHEARSAL_HOME": str(rehearsal_home),
            },
        )
        self.addCleanup(self.stop)
        ready, _, _ = select.select([self.server.stdout], [], [], 15)
        self.assertTrue(ready, "local listener did not announce its URL")
        readiness = json.loads(self.server.stdout.readline())["result"]
        self.url = readiness["url"]
        self.assertEqual(self.url, f"http://{self.authority}/")
        self.token = readiness["access_code"]
        for _ in range(30):
            try:
                self.assertEqual(self.get("/")[0], 200)
                return
            except OSError:
                time.sleep(0.1)
        self.fail("local listener did not bind")

    def open_workstation(self, page):
        page.goto(self.url, wait_until="domcontentloaded")
        self.connect_workstation(page)

    def connect_workstation(self, page):
        page.locator("#access-code").fill(self.token)
        page.locator("#connect button").click()
        page.locator("#vault-access").wait_for(state="visible", timeout=BROWSER_ASSERTION_MS)

    def managed_recovery_roots(self):
        location = tempfile.TemporaryDirectory(prefix="citadel-managed-recovery-")
        self.addCleanup(location.cleanup)
        backup = Path(location.name) / "backups"
        rehearsal = Path(location.name) / "rehearsals"
        backup.mkdir(mode=0o700)
        rehearsal.mkdir(mode=0o700)
        self.stop()
        self.start_listener(backup, rehearsal)
        return backup, rehearsal

    def test_workstation_recovery_reviews_bind_paths_and_session(self):
        backup, rehearsal = self.managed_recovery_roots()
        access = {"passphrase": "synthetic managed vault passphrase"}

        def call(operation, status=200, **fields):
            code, _, response = self.post({"operation": operation, **access, **fields},
                                         Authorization="Bearer " + self.token)
            self.assertEqual(code, status, response)
            return json.loads(response).get("result")

        def approve(plan, status=200, **fields):
            request = {key: plan[key] for key in ("action", "source_slot", "slot", "approval", "expires_ms", "max_bytes")}
            return call("workstation-backup-run", status, **{**request, "confirmed": True, **fields})

        vault = call("vault-create", name="Managed recovery fixture")["vault"]
        access["vault"] = vault
        scope = call("compartment-create", name="Restricted evidence", classification=3)["id"]
        original = call("import-text", compartment=scope, title="Synthetic original", source="Archived field measurement.")
        call("compartment-lock", compartment=scope)
        self.assertEqual(call("workstation-backup-list")["slots"], [])
        call("workstation-backup-review", 400, action="create", destination=self.tmp.name)
        call("workstation-backup-review", 400, action="create", max_bytes=0)
        call("workstation-backup-review", 400, action="create", max_bytes=68719476737)
        plan = call("workstation-backup-review", action="create")
        self.assertEqual(plan["max_bytes"], 8589934592)
        self.assertEqual(list(backup.iterdir()), [])
        approve(plan, 400, confirmed=False)
        self.stop()
        self.start_listener(backup, rehearsal)
        approve(plan, 400)
        self.assertEqual(list(backup.iterdir()), [])
        stale = call("workstation-backup-review", action="create")
        call("vault-rename", name="Renamed recovery fixture")
        approve(stale, 400)
        self.assertEqual(list(backup.iterdir()), [])

        current = call("workstation-backup-review", action="create", max_bytes=1048576)
        self.assertEqual(current["max_bytes"], 1048576)
        approve(current, 400, max_bytes=2097152)
        self.assertEqual(list(backup.iterdir()), [])
        created = approve(current)
        snapshot = backup / vault / current["slot"] / vault
        self.assertEqual(created["path"], str(snapshot))
        self.assertTrue((snapshot / "backup-manifest.json").is_file())
        approve(current, 400)
        call("workstation-backup-health", 400, slot="../" + current["slot"])
        call("workstation-backup-health", 400, slot=current["slot"], backup_passphrase="incorrect snapshot phrase")
        verified = call("workstation-backup-health", slot=current["slot"])
        self.assertEqual((verified["health"], verified["objects_verified"]), ("verified", 1))
        self.assertEqual(verified["max_age_ms"], 0)
        self.assertGreaterEqual(verified["age_ms"], 0)
        strict = call("workstation-backup-health", slot=current["slot"], require_manifest=True)
        self.assertEqual(strict["backup_format"], "citadel-backup/v1")
        self.assertIn(strict["vault_format"], (1, 2))
        stale = call("workstation-backup-health", slot=current["slot"], max_age_ms=1)
        self.assertEqual((stale["health"], stale["objects_verified"], stale["max_age_ms"]), ("stale", 1, 1))
        self.assertGreater(stale["age_ms"], stale["max_age_ms"])
        call("workstation-backup-health", 400, slot=current["slot"], max_age_ms=315360000001)
        diagnosis = {"slot": current["slot"], "require_manifest": True}
        self.assertTrue(call("workstation-backup-diagnose", **diagnosis)["verified"])
        self.assertEqual(call("workstation-backup-diagnose", **diagnosis, max_bytes=1)["code"], "byte_limit")
        self.assertEqual(call("workstation-backup-diagnose", **diagnosis,
                              backup_passphrase="incorrect snapshot phrase")["code"], "catalog_unverified")
        call("workstation-backup-diagnose", 400, slot="../" + current["slot"])
        call("workstation-backup-diagnose", 400, **diagnosis, source=str(snapshot.parent))
        call("workstation-backup-diagnose", 400, **diagnosis, destination=str(rehearsal))
        call("workstation-backup-diagnose", 400, **diagnosis, recovery_kit={})

        live = Path(self.tmp.name) / vault / "vault.json"
        live_bytes = live.read_bytes()
        planned = call("workstation-backup-review", action="rehearse", source_slot=current["slot"], max_bytes=1048576)
        approve(planned, 400, max_bytes=2097152)
        self.assertEqual(list(rehearsal.iterdir()), [])
        manifest = snapshot / "backup-manifest.json"
        protected = manifest.read_bytes()
        manifest.write_bytes(protected + b"\n")
        try:
            approve(planned, 400)
            self.assertEqual(list(rehearsal.iterdir()), [])
        finally:
            manifest.write_bytes(protected)
        restored = approve(planned)
        self.assertTrue(restored["rehearsed"])
        self.assertEqual(restored["restored_verification"]["objects_verified"], 1)
        self.assertEqual(restored["path"], str(rehearsal / vault / planned["slot"] / vault))
        self.assertEqual(live.read_bytes(), live_bytes)
        approve(planned, 400)
        self.assertEqual(call("workstation-backup-list")["rehearsals"], [{"id": planned["slot"], "state": "complete"}])

        interrupted = call("workstation-backup-review", action="create", max_bytes=2097152)
        object_path = Path(self.tmp.name) / vault / "objects" / original["id"]
        ciphertext = object_path.read_bytes()
        try:
            object_path.write_bytes(ciphertext[:-1])
            approve(interrupted, 400)
        finally:
            object_path.write_bytes(ciphertext)
        self.assertIn({"id": interrupted["slot"], "state": "staged"}, call("workstation-backup-list")["slots"])
        resume = call("workstation-backup-review", action="resume", source_slot=interrupted["slot"])
        self.assertEqual(resume["max_bytes"], 2097152)
        approve(resume, 400, max_bytes=1048576)
        approve(resume)
        self.assertEqual(call("workstation-backup-health", slot=interrupted["slot"])["objects_verified"], 1)
        small = call("workstation-backup-review", action="create", max_bytes=1)
        approve(small, 400)
        self.assertIn({"id": small["slot"], "state": "empty"}, call("workstation-backup-list")["slots"])
        small_rehearsal = call("workstation-backup-review", action="rehearse", source_slot=current["slot"], max_bytes=1)
        approve(small_rehearsal, 400)
        self.assertIn({"id": small_rehearsal["slot"], "state": "empty"}, call("workstation-backup-list")["rehearsals"])
        print("Managed recovery bound its reviewed source, destination, listener and live revision")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_creates_verifies_and_rehearses_managed_backup(self):
        self.check_recovery_keyboard_flow(use_webkit=False)
        print("Chromium reviewed, verified and rehearsed a managed encrypted backup")

    def test_managed_incremental_backup_binds_reviewed_base(self):
        backup, _ = self.managed_recovery_roots()
        original_passphrase = "synthetic incremental workstation passphrase"
        access = {"passphrase": original_passphrase}

        def call(operation, expected=200, **fields):
            code, _, body = self.post({"operation": operation, **access, **fields}, Authorization="Bearer " + self.token)
            self.assertEqual(code, expected, body)
            return json.loads(body).get("result")

        def approve(plan, expected=200, **changes):
            fields = {key: plan[key] for key in ("action", "slot", "source_slot", "base_slot", "approval", "expires_ms")}
            return call("workstation-backup-run", expected, **{**fields, **changes, "confirmed": True})

        vault = call("vault-create", name="Managed incremental fixture")["vault"]
        access["vault"] = vault
        scope = call("compartment-create", name="Protected originals", classification=0)["id"]
        call("import-text", compartment=scope, title="First original", source="Synthetic first original.")
        base = call("workstation-backup-review", action="create")
        approve(base)
        next_passphrase = "synthetic updated workstation passphrase"
        subprocess.run([REPO / "citadel", "request"], input=json.dumps({**access, "operation": "rewrap",
                       "new_passphrase": next_passphrase}) + "\n", text=True, capture_output=True, check=True, timeout=30,
                       env={**os.environ, "CITADEL_HOME": self.tmp.name})
        access["passphrase"] = next_passphrase
        call("import-text", compartment=scope, title="Second original", source="Synthetic second original.")
        call("workstation-backup-review", 400, action="create", incremental_base=str(backup))
        call("workstation-backup-review", 400, action="resume", source_slot=base["slot"], base_slot=base["slot"])
        plan = call("workstation-backup-review", action="create", base_slot=base["slot"])
        target = backup / vault / plan["slot"]
        approve(plan, 400, base_slot="")
        approve(plan, 400, base_fingerprint=[])
        manifest = backup / vault / base["slot"] / vault / "backup-manifest.json"
        contents = manifest.read_bytes()
        try:
            manifest.write_bytes(contents + b"synthetic change")
            approve(plan, 400, base_passphrase=original_passphrase)
            self.assertFalse(target.exists())
        finally:
            manifest.write_bytes(contents)
        created = approve(plan, base_passphrase=original_passphrase)
        expected_clones = os.environ.get("CITADEL_EXPECT_MANAGED_CLONES")
        if expected_clones is not None:
            self.assertEqual(created["cloned_objects"], int(expected_clones))
        else:
            self.assertIn(created["cloned_objects"], (0, 1))
        (backup / vault / base["slot"]).rename(backup / "offline-base")
        verified = call("workstation-backup-health", slot=plan["slot"], require_manifest=True)
        self.assertEqual(verified["objects_verified"], 2)
        print(f"Managed incremental backup completed with {created['cloned_objects']} cloned originals")
        if os.environ.get("CITADEL_BROWSER_TEST") == "1":
            self.check_managed_incremental_browser(access, plan["slot"], created["cloned_objects"])

    def check_managed_incremental_browser(self, access, base_slot, cloned_originals):
        from playwright.sync_api import expect, sync_playwright

        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            self.open_workstation(page)
            expect(page.locator("#access")).not_to_have_attribute("inert", "")
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            with page.expect_response(lambda response: response.request.method == "POST" and
                                      response.request.post_data_json.get("operation") == "vault-unlock") as unlocking:
                page.get_by_role("button", name="Unlock vault").click()
            self.assertTrue(unlocking.value.ok, unlocking.value.status)
            page.locator('nav button[data-view="recovery"]').click()
            page.get_by_role("combobox", name="Incremental base (optional)").select_option(base_slot)
            with page.expect_response(lambda response: response.request.method == "POST" and
                                      response.request.post_data_json.get("operation") == "workstation-backup-review") as review:
                page.get_by_role("button", name="Review new vault backup", exact=True).click()
            self.assertTrue(review.value.ok, review.value.status)
            self.assertEqual(review.value.request.post_data_json["base_slot"], base_slot)
            expect(page.get_by_label("Base backup passphrase (optional)")).to_be_visible(timeout=15000)
            with page.expect_response(lambda response: response.request.method == "POST" and
                                      response.request.post_data_json.get("operation") == "workstation-backup-run") as transfer:
                page.get_by_role("button", name="Create encrypted backup", exact=True).click()
            self.assertTrue(transfer.value.ok, transfer.value.status)
            self.assertEqual(transfer.value.request.post_data_json["base_slot"], base_slot)
            expect(page.get_by_role("heading", name="Encrypted backup completed", exact=True)).to_be_visible(timeout=15000)
            count = page.get_by_text("Cloned originals", exact=True).locator("xpath=following-sibling::dd[1]")
            expect(count).to_have_text(str(2 * cloned_originals))
            browser.close()
        print("Chromium submitted the reviewed incremental base and displayed the clone count")

    @unittest.skipUnless(os.environ.get("CITADEL_WEBKIT_TEST") == "1", "set CITADEL_WEBKIT_TEST=1")
    def test_webkit_creates_verifies_and_rehearses_managed_backup(self):
        self.check_recovery_keyboard_flow(use_webkit=True)
        print("WebKit reviewed, verified and rehearsed a managed encrypted backup")

    def check_recovery_keyboard_flow(self, use_webkit):
        from playwright.sync_api import expect, sync_playwright

        backup, rehearsal = self.managed_recovery_roots()
        access = {"passphrase": "synthetic recovery browser passphrase"}
        headers = {"Authorization": "Bearer " + self.token}

        def call(operation, **fields):
            code, _, response = self.post({"operation": operation, **access, **fields}, **headers)
            self.assertEqual(code, 200, response)
            return json.loads(response)["result"]

        vault = call("vault-create", name="Browser recovery fixture")["vault"]
        access["vault"] = vault
        scope = call("compartment-create", name="Survey evidence", classification=1)["id"]
        source = "A fictional depth reading."
        original = call("import-text", compartment=scope, title="Field card", source=source)
        with sync_playwright() as runtime:
            browser = (runtime.webkit.launch(headless=True) if use_webkit
                       else runtime.chromium.launch(executable_path=str(CHROME), headless=True))
            page = browser.new_page(viewport={"width": 320, "height": 660}, reduced_motion="reduce")
            with page.expect_response(lambda response: response.request.method == "POST" and
                                      response.request.post_data_json.get("operation") == "api-capabilities"):
                self.open_workstation(page)

            forward_tab = "Alt+Tab" if use_webkit else "Tab"
            backward_tab = "Alt+Shift+Tab" if use_webkit else "Shift+Tab"

            def activate(control, *, backwards=False):
                tab = backward_tab if backwards else forward_tab
                for _ in range(36):
                    if control.evaluate("node => document.activeElement === node"):
                        break
                    page.keyboard.press(tab)
                expect(control).to_be_focused()
                page.keyboard.press("Enter")

            def focused_heading(name):
                expect(page.get_by_role("heading", name=name, exact=True)).to_be_focused(timeout=15000)

            expect(page.locator("#access")).not_to_have_attribute("inert", "")
            page.locator("#vault").select_option(vault)
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            focused_heading("Command Center")
            activate(page.get_by_role("button", name="Modules", exact=True))
            activate(page.get_by_role("button", name="Recovery", exact=True))
            focused_heading("Recovery")
            budget = page.get_by_role("spinbutton", name="Backup, verification, and rehearsal ciphertext limit in MiB (optional)")
            budget.fill("2")
            start = page.get_by_role("button", name="Review new vault backup", exact=True)
            activate(start)
            focused_heading("Reviewed encrypted vault backup")
            expect(page.get_by_text("Ciphertext limit", exact=True)).to_be_visible()
            activate(page.get_by_role("button", name="Discard recovery review", exact=True))
            expect(start).to_be_focused()
            self.assertEqual(list(backup.iterdir()), [])
            activate(start)
            focused_heading("Reviewed encrypted vault backup")
            with page.expect_response(lambda response: response.request.method == "POST" and
                                      response.request.post_data_json.get("operation") == "workstation-backup-run") as transfer:
                activate(page.get_by_role("button", name="Create encrypted backup", exact=True))
            self.assertEqual(transfer.value.request.post_data_json["max_bytes"], 2097152)
            focused_heading("Encrypted backup completed")
            slot = call("workstation-backup-list")["slots"][0]["id"]
            activate(page.get_by_text(slot + " · Complete", exact=True), backwards=True)
            budget.fill("2")
            age_limit = page.get_by_role("spinbutton", name="Maximum backup age in days (optional)")
            age_limit.fill("0")
            self.assertFalse(age_limit.evaluate("input => input.validity.valid"))
            age_limit.fill("30")
            page.get_by_role("checkbox", name="Require a versioned manifest").check()
            backup_password = page.get_by_label("Backup passphrase (optional)", exact=True)
            backup_password.fill("incorrect synthetic backup phrase")
            verify = page.get_by_role("button", name="Verify backup", exact=True)
            activate(verify)
            focused_heading("Backup verification")
            expect(page.get_by_text("Verification failed", exact=True)).to_be_visible()
            expect(page.get_by_text("Check the archived credentials and the encrypted vault catalog.")).to_be_visible()
            expect(backup_password).to_have_value("")
            with page.expect_response(lambda response: response.request.method == "POST" and
                                      response.request.post_data_json.get("operation") == "workstation-backup-diagnose") as check:
                activate(verify, backwards=True)
            self.assertEqual(check.value.request.post_data_json["max_age_ms"], 2592000000)
            self.assertIs(check.value.request.post_data_json["require_manifest"], True)
            self.assertEqual(check.value.request.post_data_json["max_bytes"], 2097152)
            focused_heading("Backup verification")
            expect(page.get_by_text("Verification failed", exact=True)).to_have_count(0)
            expect(page.get_by_text("Vault format version", exact=True)).to_be_visible()
            expect(page.get_by_text("30 days", exact=True)).to_be_visible()
            expect(page.get_by_text("Less than one day", exact=True)).to_be_visible()
            live_catalog = Path(self.tmp.name) / vault / "vault.json"
            live_before = live_catalog.read_bytes()
            activate(page.get_by_role("button", name="Review rehearsal", exact=True), backwards=True)
            focused_heading("Reviewed recovery rehearsal")
            self.assertEqual(list(rehearsal.iterdir()), [])
            with operation_response(page, "workstation-backup-run") as rehearsal_response:
                activate(page.get_by_role("button", name="Restore and verify separate copy", exact=True))
            focused_heading("Rehearsal copy verified")
            expect(page.get_by_text("Verified restored originals", exact=True)).to_be_visible()

            response = rehearsal_response.value
            request = response.request.post_data_json
            self.assertEqual(request["action"], "rehearse")
            self.assertEqual(request["source_slot"], slot)
            result = response.json()["result"]
            restored_root = rehearsal / vault / request["slot"]
            self.assertEqual(result["path"], str(restored_root / vault))
            self.assertEqual(result["restored_verification"]["objects_verified"], 1)
            inspected = subprocess.run([REPO / "citadel", "request"], input=json.dumps({
                **access, "operation": "inspect", "compartment": scope, "id": original["id"],
            }) + "\n", env={**os.environ, "CITADEL_HOME": str(restored_root)},
                text=True, capture_output=True, check=True, timeout=15)
            restored = json.loads(inspected.stdout)["result"]
            self.assertEqual(restored["body"], source)
            self.assertEqual(restored["object"]["sha256"], original["object"]["sha256"])
            self.assertEqual(live_catalog.read_bytes(), live_before)
            activate(page.locator("#lock"))
            expect(page.get_by_role("heading", name="Rehearsal copy verified")).to_have_count(0)
            browser.close()

    def stop(self):
        self.server.terminate()
        try:
            self.server.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            self.server.kill()
            self.server.communicate(timeout=5)

    def request(self, method, path, body=None, **headers):
        with http_connection(self.port) as connection:
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()

    def get(self, path, **headers):
        return self.request("GET", path, **headers)

    def post(self, body, *, path="/api/v1/operations", **headers):
        return self.request("POST", path, json.dumps(body), **{"Content-Type": "application/json", **headers})

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_private_semantic_search(self):
        from playwright.sync_api import expect, sync_playwright

        access = {"passphrase": "fictional workstation embedding password"}
        bearer = {"Authorization": f"Bearer {self.token}"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Local embedding fixture")["vault"]
        access["compartment"] = call("compartment-create", name="Medical shift notes", classification=2)["id"]
        call("import-text", title="Operating room notes", source="Doctors perform surgery and nurses monitor recovery.")
        call("import-text", title="Astronomy notes", source="A comet travels past a distant star.")
        request = {"operation": "semantic-refresh", **access, "confirmed": True}
        denied, _, _ = self.post(request, **bearer)
        self.assertEqual(denied, 403)
        refreshed = subprocess.run([REPO / "citadel", "request"], input=json.dumps(request) + "\n",
                                   env={**os.environ, "CITADEL_HOME": self.tmp.name}, text=True,
                                   capture_output=True, check=True, timeout=15)
        self.assertEqual(json.loads(refreshed.stdout)["result"]["complete"], 2)
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page()
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(access["compartment"])
            expect(page.locator("#workstation:not([inert])")).to_be_visible()
            page.locator("#search-mode").select_option("semantic")
            page.locator("#query").fill("Surgeons operate on injured patients.")
            with page.expect_response(lambda response: response.request.method == "POST" and
                                      response.request.post_data_json.get("operation") == "search") as pending:
                page.get_by_role("button", name="Search", exact=True).click()
            response = pending.value.json()
            self.assertTrue(response["ok"], response)
            self.assertEqual(response["result"]["hits"][0]["title"], "Operating room notes", response)
            expect(page.get_by_role("button", name="Operating room notes")).to_be_visible(timeout=15000)
            expect(page.locator("#search-summary")).to_contain_text("Semantic index covers 2 of 2 records.")
            self.assertTrue(all(url.startswith(f"http://{self.authority}/") for url in requests))
            browser.close()
        print("Chromium verified scoped semantic search without browser egress")

    def test_local_api_boundaries(self):
        bearer = {"Authorization": "Bearer " + self.token}
        page_status, page_headers, _ = self.get("/")
        self.assertEqual(page_status, 200)
        self.assertEqual(header(page_headers, "cross-origin-resource-policy"), "same-origin")
        for permission in ("camera", "microphone", "geolocation", "display-capture",
                           "clipboard-read", "clipboard-write"):
            self.assertIn(f"{permission}=()", header(page_headers, "permissions-policy"))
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
        self.assertEqual(header(headers, "cross-origin-resource-policy"), "same-origin")
        self.assertIn("frame-ancestors 'none'", header(headers, "content-security-policy"))
        self.assertIsNone(header(headers, "access-control-allow-origin"))

    def test_analyst_workstation_review_is_bound_to_confirmed_cli_execution(self):
        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic local analyst review passphrase"}
        captured = []

        class Provider(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                captured.append((self.path, body))
                public = json.loads(json.loads(body)["messages"][1]["content"])
                choices = [] if public["query"] == "Where is the Meridian permit number?" else [1]
                response = json.dumps({"done": True, "message": {"content": json.dumps({"choices": choices})},
                    "prompt_eval_count": 153, "prompt_eval_cached_count": 12, "eval_count": 8,
                    "total_duration": 327350023, "load_duration": 1000000,
                    "prompt_eval_duration": 7000000, "eval_duration": 4000000,
                    "debug": "provider-only diagnostic fixture"}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)

        provider = http.server.ThreadingHTTPServer(("127.0.0.1", 11435), Provider)
        thread = threading.Thread(target=provider.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(provider.server_close)
        self.addCleanup(thread.join, 3)
        self.addCleanup(provider.shutdown)

        def call(operation, expected=200, **fields):
            status, headers, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, expected, body)
            self.assertEqual(header(headers, "cache-control"), "no-store")
            return json.loads(body).get("result")

        def cli(arguments, fields):
            process = subprocess.run([REPO / "citadel", "--json", *arguments], input=json.dumps({
                **access, **fields,
            }) + "\n", capture_output=True, text=True, timeout=25,
                env={**os.environ, "CITADEL_HOME": self.tmp.name})
            return json.loads(process.stdout)

        profile = call("analyst-profile")
        access["vault"] = call("vault-create", name="Analyst handoff fixture")["vault"]
        scope = call("compartment-create", name="Public review", classification=0)["id"]
        other = call("compartment-create", name="Different review", classification=0)["id"]
        excerpt = "Meridian water level 47."
        original = synthetic_pdf(["", excerpt])
        public = call("import-selected-file", compartment=scope, title="Survey notes", classification=0,
                      filename="survey.pdf", source=base64.b64encode(original).decode("ascii"))
        call("import-text", compartment=scope, title="Private measurement", classification=1,
             source="Meridian private review canary.")
        question = {"compartment": scope, "query": "What did the Meridian survey record?",
                    "retrieval_query": "Meridian", "model": profile["models"][0]}
        call("analyst-review", expected=400, **question)
        self.assertTrue(cli(["request"], {"operation": "compartment-policy", "compartment": scope,
                                       "model_enabled": True})["ok"])
        self.assertEqual(self.post({"operation": "analyst-review", **access, **question})[0], 403)
        thread = call("conversation-create", compartment=scope, title="Reservoir question", subject=public["id"])
        saved = call("conversation-append", compartment=scope, id=thread["id"], body="Meridian transcript-history fixture.")
        call("import-text", compartment=scope, title="Unrelated public Meridian copy", classification=0,
             source="Meridian unrelated public text.")
        reviewed = call("analyst-review", **question, report_draft_title="Reviewed public excerpts", conversation=saved["id"])
        self.assertEqual(reviewed["sha256"], hashlib.sha256(reviewed["payload"].encode()).hexdigest())
        self.assertEqual([hit["id"] for hit in reviewed["sources"]], [public["id"]])
        self.assertEqual(reviewed["sources"][0]["excerpt"], excerpt)
        source = reviewed["sources"][0]["source"]
        self.assertEqual(source["original_sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(source["part"], "Page 2")
        self.assertEqual((source["part_start"], source["part_end"]), (0, len(excerpt)))
        self.assertNotIn("private review canary", reviewed["payload"])
        self.assertNotIn("transcript-history fixture", reviewed["payload"])
        self.assertNotIn("unrelated public text", reviewed["payload"])
        handoff = {"compartment": scope, "id": reviewed["id"]}
        call("analyst-approve", expected=403, **handoff)
        call("analyst-discard-review", expected=400, compartment=other, id=reviewed["id"])
        self.assertFalse(cli(["analyst", "run-reviewed", "--stdin"], handoff)["ok"])
        self.assertFalse(cli(["analyst", "run-reviewed", "--stdin"], {**handoff, "confirmed": True,
                          "compartment": other})["ok"])
        self.assertFalse(cli(["analyst", "run-reviewed", "--stdin"], {**handoff, "confirmed": True,
                          "report_draft_title": "Unapproved draft destination"})["ok"])
        self.assertEqual(captured, [])

        approved = cli(["analyst", "run-reviewed", "--stdin"], {**handoff, "confirmed": True})
        self.assertTrue(approved["ok"], approved)
        self.assertEqual(approved["result"]["sources"], reviewed["sources"])
        selected_assessment = {"state": "model-selected-candidates", "candidate_count": 1}
        self.assertEqual(approved["result"]["evidence_assessment"], selected_assessment)
        measured = approved["result"]["performance"]
        self.assertTrue(measured["provider_contacted"])
        self.assertGreaterEqual(measured["elapsed_ms"], 0)
        self.assertEqual(measured["usage"], {"input_tokens": 153, "cached_input_tokens": 12, "output_tokens": 8,
            "provider_total_ns": 327350023, "model_load_ns": 1000000, "prompt_eval_ns": 7000000, "token_eval_ns": 4000000})
        draft = call("inspect", compartment=scope, id=approved["result"]["report_draft"])
        self.assertEqual(draft["title"], reviewed["report_draft_title"])
        self.assertEqual(draft["details"]["approved_payload_sha256"], reviewed["sha256"])
        self.assertEqual(draft["details"]["evidence_assessment"], selected_assessment)
        conversation = call("conversation-read", compartment=scope, id=approved["result"]["conversation"])
        self.assertEqual([turn["event"] for turn in conversation["turns"]], ["operator", "model"])
        evidence = conversation["turns"][1]["model_receipt"]
        self.assertEqual(evidence["approved_payload_sha256"], reviewed["sha256"])
        self.assertEqual(evidence["citations"][0]["id"], public["id"])
        self.assertEqual(draft["details"]["citations"], evidence["citations"])
        self.assertEqual(draft["details"]["citations"][0]["source"], source)
        self.assertEqual(evidence["performance"], measured)
        self.assertEqual(evidence["evidence_assessment"], selected_assessment)
        self.assertEqual(captured, [("/api/chat", reviewed["payload"].encode())])
        self.assertFalse(cli(["analyst", "run-reviewed", "--stdin"], {**handoff, "confirmed": True})["ok"])
        new_head = approved["result"]["conversation"]
        stale_thread = call("analyst-review", **question, conversation=new_head)
        reset = call("conversation-reset", compartment=scope, id=new_head)
        self.assertFalse(cli(["analyst", "run-reviewed", "--stdin"], {"id": stale_thread["id"],
                            "compartment": scope, "confirmed": True})["ok"])
        absent = call("analyst-review", **{**question, "retrieval_query": "absent-fixture"},
                      conversation=reset["id"])
        abstained = cli(["analyst", "run-reviewed", "--stdin"], {"id": absent["id"], "compartment": scope,
                         "confirmed": True})["result"]
        self.assertEqual(abstained["status"], "insufficient-evidence")
        self.assertEqual(abstained["evidence_assessment"], {"state": "no-public-candidates", "candidate_count": 0})
        state = call("conversation-read", compartment=scope, id=abstained["conversation"])
        self.assertEqual(state["context_after"], reset["id"])
        self.assertEqual(state["turns"][-1]["model_receipt"]["status"], "insufficient-evidence")
        self.assertEqual(state["turns"][-1]["model_receipt"]["evidence_assessment"], abstained["evidence_assessment"])
        self.assertIn("No matching Public excerpts were available", state["turns"][-1]["body"])
        empty_performance = state["turns"][-1]["model_receipt"]["performance"]
        self.assertFalse(empty_performance["provider_contacted"])
        self.assertEqual(empty_performance["usage"], {})
        performance = call("analyst-performance", compartment=scope)["runs"]
        self.assertEqual(performance, [empty_performance, measured])
        self.assertEqual(call("analyst-performance", compartment=other)["runs"], [])
        self.assertNotIn("provider-only", json.dumps(performance))
        self.assertNotIn(question["query"], json.dumps(performance))
        discarded = call("analyst-review", **question)
        self.assertTrue(call("analyst-discard-review", compartment=scope, id=discarded["id"])["discarded"])
        self.assertFalse(cli(["analyst", "run-reviewed", "--stdin"], {"id": discarded["id"],
                            "compartment": scope, "confirmed": True})["ok"])
        stale = call("analyst-review", **question)
        call("import-text", compartment=scope, title="Meridian new source", classification=0,
             source="Meridian revised reading changes the proposed context.")
        self.assertFalse(cli(["analyst", "run-reviewed", "--stdin"], {"id": stale["id"],
                            "compartment": scope, "confirmed": True})["ok"])
        self.assertEqual(len(captured), 1)
        irrelevant = call("analyst-review", **{**question, "query": "Where is the Meridian permit number?"},
                          conversation=abstained["conversation"], report_draft_title="No draft from abstention")
        outcome = cli(["analyst", "run-reviewed", "--stdin"], {
            "id": irrelevant["id"], "compartment": scope, "confirmed": True,
        })["result"]
        self.assertEqual(outcome["status"], "insufficient-evidence")
        self.assertEqual(outcome["evidence_assessment"], {"state": "model-abstained", "candidate_count": 1})
        self.assertEqual(outcome["sources"], [])
        self.assertTrue(outcome["performance"]["provider_contacted"])
        self.assertNotIn("report_draft", outcome)
        saved = call("conversation-read", compartment=scope, id=outcome["conversation"])["turns"][-1]
        self.assertIn("The local model selected none of the reviewed excerpts.", saved["body"])
        self.assertEqual(saved["model_receipt"]["evidence_assessment"], outcome["evidence_assessment"])
        self.assertEqual(captured[-1], ("/api/chat", irrelevant["payload"].encode()))
        self.assertEqual(len(captured), 2)

        if os.environ.get("CITADEL_BROWSER_TEST") == "1":
            from playwright.sync_api import expect, sync_playwright

            with sync_playwright() as runtime:
                browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
                page = browser.new_page()
                self.open_workstation(page)
                page.locator("#vault").select_option(access["vault"])
                page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
                page.get_by_role("button", name="Unlock vault").click()
                page.locator("#compartment").select_option(scope)
                page.locator('nav button[data-view="analyst"]').click()
                page.get_by_role("button", name="Reservoir question", exact=True).click()
                history = page.locator(".conversation-turns")
                prompt = "Compare the cited originals with the question before relying on this selection."
                expect(history.get_by_text(prompt, exact=True)).to_have_count(1)
                selected = history.get_by_role("listitem").filter(has=page.get_by_text(prompt, exact=True))
                expect(selected.get_by_text("Model evidence selection", exact=True)).to_be_visible()
                expect(history.get_by_text("No matching Public excerpts were available", exact=False)).to_be_visible()
                expect(history.get_by_text("The local model selected none of the reviewed excerpts.", exact=False)).to_be_visible()
                selected.get_by_role("button", name="Open cited source " + public["id"], exact=True).click()
                expect(page.locator(".record-view").get_by_role("heading", name="Survey notes", exact=True)).to_be_visible()
                page.locator('nav button[data-view="dossiers"]').click()
                review_evidence = page.get_by_role("button", name="Review selected excerpts", exact=True)
                expect(review_evidence).to_be_disabled()
                page.get_by_label("AI-selected evidence", exact=True).select_option(draft["id"])
                review_evidence.click()
                inspector = page.locator(".record-view")
                expect(inspector.get_by_role("heading", name=draft["title"], exact=True)).to_be_focused()
                for value in (question["query"], question["model"], reviewed["sha256"]):
                    expect(inspector.get_by_text(value, exact=True)).to_be_visible()
                expect(inspector.get_by_role("region", name="Model-selected excerpts")).to_contain_text(excerpt)
                expect(inspector.get_by_text("Page 2", exact=True)).to_be_visible()
                inspector.get_by_role("button", name="Open cited source " + public["id"], exact=True).click()
                expect(inspector.get_by_role("heading", name="Survey notes", exact=True)).to_be_focused()
                expect(inspector.get_by_role("heading", name="Page 2", exact=True)).to_be_visible()
                expect(inspector.get_by_role("region", name="Extracted document text").locator("mark")).to_have_text(excerpt)
                page.get_by_label("Report title", exact=True).fill("Reviewed survey findings")
                page.get_by_role("button", name="Create report", exact=True).click()
                expect(inspector.get_by_role("heading", name="Reviewed survey findings", exact=True)).to_be_visible()
                inspector.get_by_role("button", name="Open AI-selected drafting evidence", exact=True).click()
                expect(inspector.get_by_role("heading", name=draft["title"], exact=True)).to_be_focused()
                browser.close()
            print("Chromium verified the source-review prompt and opened the cited original")
            print("Chromium reviewed Analyst drafting evidence before attachment and from the saved report")
            print("Chromium opened the exact approved PDF passage from the Analyst report draft")
        print("Workstation review authorized exactly one byte-matched local CLI payload")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_reviews_and_discards_analyst_payload(self):
        from playwright.sync_api import expect, sync_playwright

        authorization = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic analyst browser passphrase"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **authorization)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Browser Analyst review fixture")["vault"]
        scope = call("compartment-create", name="Public Analyst review", classification=0)["id"]
        disabled = call("compartment-create", name="Provider disabled", classification=0)["id"]
        subprocess.run([REPO / "citadel", "request"], input=json.dumps({
            "operation": "compartment-policy", **access, "compartment": scope, "model_enabled": True,
        }) + "\n", text=True, capture_output=True, timeout=30, check=True,
            env={**os.environ, "CITADEL_HOME": self.tmp.name})
        call("import-text", compartment=scope, title="Public water log", classification=0,
             source="The Meridian water level was 47 units.")
        call("import-text", compartment=scope, title="Restricted source", classification=2,
             source="Meridian restricted browser canary.")

        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page()
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            workstation = page.locator("#workstation")
            expect(workstation).to_be_visible()
            expect(workstation).not_to_have_attribute("inert", "")
            page.locator("#compartment").select_option(disabled)
            expect(workstation).not_to_have_attribute("inert", "")
            page.locator('nav button[data-view="analyst"]').click()
            expect(page.get_by_role("heading", name="Local source lookup")).to_be_visible()
            expect(workstation).not_to_have_attribute("inert", "")
            expect(page.get_by_role("heading", name="Review a local model request")).to_have_count(0)
            page.locator("#compartment").select_option(scope)
            page.get_by_label("Public question").fill("What was the Meridian water level?")
            expect(page.locator("#analyst-model-caution")).to_be_visible()
            expect(page.locator("#analyst-review-model")).to_have_attribute("aria-describedby", "analyst-model-caution")
            page.get_by_label("Source search phrase").fill("Meridian")
            page.get_by_label("Draft note title (optional)").fill("Water level evidence draft")
            page.get_by_role("button", name="Prepare approval review").click()
            payload = page.get_by_label("Exact provider payload text", exact=True)
            expect(payload).to_contain_text("47 units")
            expect(payload).not_to_contain_text("restricted browser canary")
            expect(page.get_by_text("Water level evidence draft", exact=True)).to_be_visible()
            command = page.get_by_label("Terminal approval command").text_content()
            self.assertTrue(command.startswith(f"./citadel --json analyst run-reviewed {access['vault']} {scope} "))
            self.assertTrue(command.endswith(" --confirm"))
            self.assertNotIn(access["passphrase"], command)
            self.assertEqual(json.loads(payload.text_content())["model"], "qwen2.5-coder:1.5b-instruct")
            page.get_by_role("button", name="Discard review").click()
            expect(payload).to_have_count(0)
            expect(page.get_by_text("Review discarded.", exact=True)).to_be_visible()
            self.assertTrue(all(url.startswith(f"http://{self.authority}/") for url in requests))
            page.locator("#lock").click()
            expect(page.get_by_label("Public question")).to_have_count(0)
            browser.close()
        print("Chromium reviewed and discarded an exact Public model payload without provider traffic")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_reviews_and_transfers_courier_bundle(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic Courier browser vault passphrase"}
        package_password = "synthetic encrypted package passphrase"

        def call(operation, **fields):
            code, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(code, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Courier workstation fixture")["vault"]
        source = call("compartment-create", name="Survey source", classification=1)["id"]
        target = call("compartment-create", name="Review destination", classification=2)["id"]
        card = call("import-text", compartment=source, title="Survey field card",
                    source="Raw field serial 99412. Survey depth 5 metres.", classification=1)
        call("record-add", compartment=source, kind="note", title="Survey briefing",
             body="Use the verified depth.", refs=[card["id"]])
        call("import-text", compartment=source, title="Restricted card", source="Scope canary", classification=3)
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(accept_downloads=True)
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            workstation = page.locator("#workstation")
            expect(workstation).to_be_visible()
            expect(workstation).not_to_have_attribute("inert", "")
            page.locator("#compartment").select_option(source)
            expect(workstation).not_to_have_attribute("inert", "")
            page.get_by_role("button", name="Courier", exact=True).click()
            expect(page.get_by_role("button", name="Add Restricted card")).to_have_count(0)
            page.get_by_role("button", name="Add Survey briefing", exact=True).click()
            expect(page.get_by_role("heading", name="Selected records (2)")).to_be_visible()
            summary = page.get_by_text("Survey field card", exact=True)
            summary.click()
            projected_card = summary.locator("..")
            projected_card.get_by_label("Use replacement text").check()
            projected_card.get_by_label("Replacement text", exact=True).fill("Survey depth 5 metres.")
            expect(projected_card.get_by_label("Include verified original")).to_be_disabled()
            page.get_by_role("button", name="Review export", exact=True).click()
            expect(page.get_by_role("heading", name="Reviewed export")).to_be_visible()
            expect(page.get_by_text("Raw field serial 99412.", exact=False)).to_have_count(0)
            page.get_by_role("button", name="Discard export review", exact=True).click()
            expect(page.get_by_role("heading", name="Reviewed export")).to_have_count(0)
            page.get_by_role("button", name="Review export", exact=True).click()
            page.get_by_label("New package passphrase").fill(package_password)
            page.get_by_role("button", name="Create encrypted package").click()
            expect(page.get_by_role("heading", name="Encrypted package ready")).to_be_visible()
            encrypted = page.get_by_label("Encrypted package JSON", exact=True).input_value()
            self.assertNotIn("Survey depth", encrypted)
            self.assertNotIn(package_password, encrypted)
            with page.expect_download() as downloaded:
                page.get_by_role("button", name="Download encrypted package").click()
            path = downloaded.value.path()
            self.assertEqual(path.read_text(), encrypted)
            page.locator("#compartment").select_option(target)
            expect(page.get_by_label("Encrypted package JSON", exact=True)).to_have_count(0)
            expect(workstation).not_to_have_attribute("inert", "")
            page.get_by_label("Encrypted package file").set_input_files(path)
            page.get_by_label("Incoming package passphrase", exact=True).fill(package_password)
            with operation_response(page, "courier-bundle-review") as review_response:
                page.get_by_role("button", name="Review import", exact=True).click()
            self.assertEqual(review_response.value.status, 200)
            expect(page.get_by_role("heading", name="Reviewed import into Review destination")).to_be_visible()
            self.assertEqual(call("records", compartment=target)["total"], 0)
            page.get_by_label("Confirm incoming package passphrase", exact=True).fill(package_password)
            page.get_by_role("button", name="Import reviewed package").click()
            expect(page.get_by_text("Imported 2 records.", exact=True)).to_be_visible()
            page.get_by_label("Paste encrypted package JSON").fill(encrypted)
            page.get_by_label("Incoming package passphrase", exact=True).fill(package_password)
            page.get_by_role("button", name="Review import", exact=True).click()
            expect(page.get_by_text("This package was already imported into this compartment.")).to_be_visible()
            expect(page.get_by_role("button", name="Import reviewed package")).to_have_count(0)
            self.assertTrue(all(url.startswith(f"http://{self.authority}/") for url in requests), requests)
            page.locator("#lock").click()
            expect(page.get_by_role("heading", name="Reviewed import into Review destination")).to_have_count(0)
            browser.close()
        records = call("records", compartment=target)["records"]
        self.assertEqual([record["classification"] for record in records], [2, 2])
        restored = next(record for record in records if record["kind"] == "document")
        copy = call("inspect", compartment=target, id=restored["id"])
        self.assertEqual(copy["body"], "Survey depth 5 metres.")
        print("Chromium reviewed, downloaded, and imported a redacted Courier bundle in scope")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_checks_pinned_courier_recipient_and_sender(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        passphrase = "synthetic recipient exchange passphrase"

        def call(operation, **fields):
            code, _, body = self.post({"operation": operation, "passphrase": passphrase, **fields}, **bearer)
            self.assertEqual(code, 200, body)
            return json.loads(body)["result"]

        sender = call("vault-create", name="Sending vault")["vault"]
        recipient = call("vault-create", name="Receiving vault")["vault"]
        source = call("compartment-create", vault=sender, name="Survey scope", classification=0)["id"]
        target = call("compartment-create", vault=recipient, name="Recipient review", classification=0)["id"]
        original = call("import-text", vault=sender, compartment=source, title="Original field reading",
                        source="An observed value of 41 units.", classification=0)
        sender_key = call("courier-identity", vault=sender)["signing_key"]
        destination = call("courier-identity", vault=recipient)["destination"]
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(user_agent="CitadelDesktop courier compatibility fixture")
            self.open_workstation(page)
            workstation = page.locator("#workstation")

            def unlock(vault, scope):
                page.locator("#vault").select_option(vault)
                page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(passphrase)
                with operation_response(page, "workstation-overview") as overview:
                    with operation_response(page, "vault-unlock") as unlocked:
                        page.get_by_role("button", name="Unlock vault").click()
                    self.assertEqual(unlocked.value.status, 200)
                self.assertEqual(overview.value.status, 200)
                expect(workstation).to_be_visible()
                expect(workstation).not_to_have_attribute("inert", "")
                page.locator("#compartment").select_option(scope)
                expect(workstation).not_to_have_attribute("inert", "")
                page.get_by_role("button", name="Courier", exact=True).click()
                expect(workstation).not_to_have_attribute("inert", "")

            unlock(sender, source)
            page.get_by_role("button", name="Add Original field reading", exact=True).click()
            page.get_by_text("Original field reading", exact=True).click()
            page.get_by_label("Include verified original").check()
            page.get_by_label("Pinned recipient destination").fill(destination)
            page.get_by_role("button", name="Review export", exact=True).click()
            expect(page.get_by_role("heading", name="Reviewed export")).to_be_visible()
            expect(page.get_by_label("New package passphrase")).to_have_count(0)
            page.get_by_role("button", name="Create encrypted package").click()
            page.get_by_role("heading", name="Encrypted package ready").wait_for()
            encrypted = page.get_by_label("Encrypted package JSON", exact=True).input_value()
            expect(page.get_by_role("button", name="Download encrypted package")).to_have_count(0)
            page.get_by_role("button", name="Select encrypted package JSON").click()
            self.assertTrue(page.get_by_label("Encrypted package JSON", exact=True).evaluate(
                "field => field.selectionStart === 0 && field.selectionEnd === field.value.length"))
            self.assertEqual(json.loads(encrypted)["destination"], destination)
            page.locator("#lock").click()
            unlock(recipient, target)
            page.get_by_label("Paste encrypted package JSON").fill(encrypted)
            page.get_by_label("Pinned sender signing key").fill("0" * 64)
            page.get_by_role("button", name="Review import", exact=True).click()
            expect(workstation).not_to_have_attribute("inert", "")
            expect(page.get_by_role("button", name="Import reviewed package")).to_have_count(0)
            page.get_by_label("Pinned sender signing key").fill(sender_key)
            page.get_by_role("button", name="Review import", exact=True).click()
            expect(page.get_by_role("heading", name="Reviewed import into Recipient review")).to_be_visible()
            expect(page.get_by_text("Verified sender signing key", exact=True)).to_be_visible()
            page.get_by_role("button", name="Import reviewed package").click()
            expect(page.get_by_text("Imported 1 record.", exact=True)).to_be_visible()
            browser.close()
        restored = call("records", vault=recipient, compartment=target)["records"][0]
        evidence = call("evidence-verify", vault=recipient, compartment=target, id=restored["id"])
        self.assertEqual(evidence["evidence"]["sha256"], original["object"]["sha256"])
        print("Chromium verified a pinned Courier sender and preserved the exact recipient original")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_updates_mission_and_task(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic mission browser passphrase"}

        def call(operation, **fields):
            code, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(code, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Mission Browser fixture")["vault"]
        scope = call("compartment-create", name="Survey scope", classification=0)["id"]
        initial = call("record-add", compartment=scope, kind="mission", title="Survey plan",
                       body="Verify the observations.")["id"]
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page()
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            workstation = page.locator("#workstation")
            expect(workstation).to_be_visible()
            expect(workstation).not_to_have_attribute("inert", "")
            page.locator("#compartment").select_option(scope)
            expect(workstation).not_to_have_attribute("inert", "")
            page.get_by_role("button", name="Missions", exact=True).click()
            page.get_by_role("button", name="Survey plan", exact=True).click()
            panel = page.locator(".record-view")
            panel.get_by_text("Edit mission plan", exact=True).click()
            panel.get_by_label("Acceptance criteria").fill("Compare both field cards.")
            panel.get_by_role("button", name="Save mission plan").click()
            expect(panel.get_by_text("Compare both field cards.", exact=True)).to_be_visible()
            panel.get_by_text("Add a task", exact=True).click()
            panel.get_by_label("New task title").fill("Check first field card")
            panel.get_by_label("New task assignee").fill("Field reviewer")
            panel.get_by_role("button", name="Add task", exact=True).click()
            expect(panel.get_by_text("Check first field card · Pending", exact=True)).to_be_visible()
            panel.get_by_role("button", name="Set ready", exact=True).click()
            panel.get_by_role("button", name="Set active", exact=True).click()
            panel.get_by_text("Check first field card · Pending", exact=True).click()
            panel.get_by_label("Task status").select_option("completed")
            panel.get_by_role("button", name="Save task", exact=True).click()
            expect(panel.get_by_text("Check first field card · Completed", exact=True)).to_be_visible()
            panel.get_by_role("button", name="Set under review", exact=True).click()
            panel.get_by_role("button", name="Set completed", exact=True).click()
            expect(panel.get_by_role("button", name="Set archived", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="Survey plan", exact=True)).to_have_count(1)
            panel.get_by_text("Execution history", exact=True).click()
            panel.get_by_role("button", name="Created · Draft").click()
            expect(panel.get_by_text("Draft", exact=True)).to_be_visible()
            expect(panel.get_by_role("button", name="Set ready", exact=True)).to_have_count(0)
            expect(panel.get_by_text("Add a task", exact=True)).to_have_count(0)
            browser.close()
        self.assertFalse(call("mission-read", compartment=scope, id=initial)["current"])
        print("Chromium edited a mission plan, assigned and completed a task, and opened read-only history")

    def test_demo_seeds_a_verified_backup(self):
        backup_home = tempfile.TemporaryDirectory(prefix="citadel-demo-backup-")
        self.addCleanup(backup_home.cleanup)
        env = {**os.environ, "CITADEL_HOME": self.tmp.name}

        def seed(destination):
            return subprocess.run([REPO / "citadel", "--json", "demo", "--backup-to", destination],
                                  capture_output=True, text=True, timeout=90, env=env)

        nested = Path(self.tmp.name) / "nested-backup"
        nested.mkdir(mode=0o700)
        self.assertEqual(seed("relative-backup").returncode, 2)
        self.assertNotEqual(seed(str(nested)).returncode, 0)
        listed = subprocess.run([REPO / "citadel", "--json", "vault-list"], capture_output=True,
                                text=True, timeout=15, check=True, env=env)
        self.assertEqual(json.loads(listed.stdout)["result"]["vaults"], [])

        seeded = seed(backup_home.name)
        self.assertEqual(seeded.returncode, 0, seeded.stdout + seeded.stderr)
        demo = json.loads(seeded.stdout)["result"]
        backup = demo["backup_verification"]
        self.assertEqual(backup["backup_format"], "citadel-backup/v1")
        self.assertEqual(backup["health"], "verified")
        self.assertGreaterEqual(backup["objects_verified"], 3)
        vault, archive = demo["vaults"]
        self.assertTrue((Path(backup_home.name) / vault / "backup-manifest.json").is_file())
        self.assertFalse((Path(backup_home.name) / archive).exists())

        access = {"vault": vault, "passphrase": demo["demo_passphrase"]}
        checked = subprocess.run([REPO / "citadel", "request"], capture_output=True, text=True,
                                 input=json.dumps({"operation": "backup-verify", "source": backup_home.name,
                                                   **access}) + "\n", timeout=30, check=True, env=env)
        verified = json.loads(checked.stdout)["result"]
        self.assertGreaterEqual(verified.pop("age_ms"), 0)
        stable_backup = backup.copy()
        self.assertGreaterEqual(stable_backup.pop("age_ms"), 0)
        self.assertEqual(verified, stable_backup)
        bearer = {"Authorization": "Bearer " + self.token}
        status, _, body = self.post({"operation": "workstation-backup-list", **access}, **bearer)
        self.assertEqual(status, 200, body)
        completed = json.loads(body)["result"]["last_completed"]
        self.assertEqual(completed["snapshot_id"], backup["backup_id"])
        self.assertEqual(completed["ciphertext_bytes"], backup["ciphertext_bytes"])

        def demo_result(operation, scope, vault_id=vault, **fields):
            code, _, body = self.post({"operation": operation, **access, "vault": vault_id,
                                      "compartment": scope, **fields}, **bearer)
            self.assertEqual(code, 200, body)
            return json.loads(body)["result"]

        tour = demo["tour"]
        board = demo_result("board-read", tour["lab"], id=tour["board"])
        self.assertEqual(board["name"], "Meridian calibration evidence board")
        self.assertTrue(any(card["kind"] == "image" for card in board["cards"]))
        mission = demo_result("mission-read", tour["lab"], id=tour["mission"])
        self.assertEqual(mission["status"], "active")
        self.assertEqual(len(mission["tasks"]), 3)
        self.assertEqual(len(demo_result("automation-list", tour["lab"])["automations"]), 2)
        self.assertTrue(demo_result("diagnostics-history", tour["lab"])["history"])
        archived_records = demo_result("records", tour["received_evidence"], vault_id=archive)
        self.assertIn("Receipt desk handoff", {record["title"] for record in archived_records["records"]})
        print("The synthetic demo published an encrypted backup and independently verified its receipt")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_demo_opens_the_scripted_evidence_source(self):
        from playwright.sync_api import expect, sync_playwright

        def seed_demo():
            return subprocess.run([REPO / "citadel", "--json", "demo"], capture_output=True, text=True,
                                  timeout=90, env={**os.environ, "CITADEL_HOME": self.tmp.name})

        seeded = seed_demo()
        self.assertEqual(seeded.returncode, 0, seeded.stderr)
        demo = json.loads(seeded.stdout)["result"]
        self.assertEqual(demo["mode"], "synthetic")
        self.assertEqual(len(demo["vaults"]), 2)
        self.assertNotEqual(seed_demo().returncode, 0)
        access = {"vault": demo["vaults"][0], "passphrase": demo["demo_passphrase"]}
        bearer = {"Authorization": "Bearer " + self.token}
        status, _, body = self.post({"operation": "compartments", **access}, **bearer)
        self.assertEqual(status, 200, body)
        compartments = json.loads(body)["result"]["compartments"]
        public = next(scope for scope in compartments if scope["name"] == "Public training material")
        self.assertEqual(public["classification"], 0)

        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            self.open_workstation(page)
            expect(page.locator("#vault option")).to_have_count(2)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            nav_icons = page.locator('#workstation-nav button[data-view] > svg.tabler-icon[aria-hidden="true"]')
            expect(nav_icons).to_have_count(22)
            page.locator("#compartment").select_option(demo["tour"]["lab"])
            page.get_by_role("button", name="Intelligence Board", exact=True).click()
            expect(page.locator("#view-title > svg.tabler-icon")).to_be_visible()
            page.get_by_label("Saved boards", exact=True).select_option(demo["tour"]["board"])
            expect(page.get_by_role("button", name="Move Calibration plate", exact=True)).to_be_visible()
            page.locator("#compartment").select_option(public["id"])
            page.locator('nav button[data-view="analyst"]').click()
            page.get_by_role("button", name="Citation walkthrough · scripted example", exact=True).click()
            inspector = page.locator(".record-view")
            history = inspector.locator(".conversation-turns")
            expect(history.get_by_text("Operator turn", exact=True)).to_be_visible()
            expect(history.get_by_text("Scripted response: The training bulletin records a reference valve.",
                                       exact=False)).to_be_visible()
            expect(inspector.get_by_role("button", name="Review model turn", exact=True)).to_have_count(0)
            history.get_by_role("button", name="Open source").click()
            expect(inspector.get_by_role("heading", name="Meridian public bulletin · synthetic", exact=True)).to_be_visible()
            self.assertEqual(errors, [])
            browser.close()
        print("Chromium opened the scripted demo evidence from its saved conversation")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_saves_and_forks_document_conversation(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic saved conversation passphrase"}

        def call(operation, **fields):
            status, _, response = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, response)
            return json.loads(response)["result"]

        access["vault"] = call("vault-create", name="Browser conversation fixture")["vault"]
        scope = call("compartment-create", name="Field notes scope", classification=1)["id"]
        original = call("import-text", compartment=scope, title="Original reservoir survey",
                        source="The reservoir survey records a fictional reading of 47.")
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page()
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            page.locator('nav button[data-view="documents"]').click()
            page.get_by_role("button", name="Original reservoir survey", exact=True).click()
            inspector = page.locator(".record-view")

            def update_conversation(operation, button):
                with operation_response(page, "conversation-read") as opened:
                    with operation_response(page, operation) as changed:
                        inspector.get_by_role("button", name=button, exact=True).click()
                    self.assertEqual(changed.value.status, 200)
                self.assertEqual(opened.value.status, 200)

            update_conversation("conversation-create", "Start conversation")
            expect(inspector.get_by_role("heading", name="Conversation · Original reservoir survey")).to_be_visible()
            expect(inspector.get_by_role("button", name="Open document · Original reservoir survey")).to_be_visible()
            inspector.get_by_label("Operator turn").fill("The first inspection noted a blue marker.")
            update_conversation("conversation-append", "Save turn")
            expect(inspector.get_by_text("The first inspection noted a blue marker.", exact=True)).to_be_visible()
            update_conversation("conversation-reset", "Reset active context")
            expect(inspector.get_by_text("Active context starts after the latest reset.", exact=True)).to_be_visible()
            inspector.get_by_text("Branch conversation", exact=True).click()
            inspector.get_by_label("Branch title").fill("Separate reservoir review")
            update_conversation("conversation-branch", "Create branch")
            expect(inspector.get_by_role("heading", name="Separate reservoir review")).to_be_visible()
            expect(inspector.get_by_role("button", name="Open branch source")).to_be_visible()
            page.locator('nav button[data-view="analyst"]').click()
            page.get_by_label("Search conversations").fill("blue marker")
            with operation_response(page, "conversation-list") as search:
                page.get_by_role("button", name="Find conversations").click()
            self.assertEqual(search.value.status, 200)
            page.get_by_role("button", name="Separate reservoir review", exact=True).click()
            inspector.get_by_role("button", name="Review conversation deletion").click()
            expect(inspector.get_by_text("Review includes 1 saved version", exact=False)).to_be_visible()
            with operation_response(page, "conversation-list") as listed:
                with operation_response(page, "conversation-delete") as deleted:
                    inspector.get_by_role("button", name="Delete reviewed conversation").click()
                self.assertEqual(deleted.value.status, 200)
            self.assertEqual(listed.value.status, 200)
            expect(page.get_by_role("button", name="Separate reservoir review", exact=True)).to_have_count(0)
            expect(page.get_by_role("button", name="Conversation · Original reservoir survey", exact=True)).to_be_visible()
            self.assertTrue(call("evidence-verify", compartment=scope, id=original["id"])["verified"])
            page.locator("#lock").click()
            expect(page.get_by_role("heading", name="Saved conversations")).to_have_count(0)
            browser.close()
        print("Chromium saved, searched, reset, branched and deleted a scoped document conversation")

    def test_versioned_api_contract_errors_and_rate_limit(self):
        path = "/api/v1/capabilities"
        bearer = {"Authorization": "Bearer " + self.token}

        def error(result, status, code):
            actual, headers, body = result
            self.assertEqual(actual, status, body)
            self.assertEqual(header(headers, "x-citadel-api-version"), "1")
            self.assertEqual(header(headers, "cache-control"), "no-store")
            self.assertIsNone(header(headers, "access-control-allow-origin"))
            self.assertEqual(json.loads(body)["code"], code)

        error(self.get(path), 403, "authorization_required")
        error(self.get(path, Origin="http://example.invalid", **bearer), 403, "authorization_required")
        status, headers, body = self.get(path, **bearer)
        self.assertEqual(status, 200)
        self.assertEqual(header(headers, "x-citadel-api-version"), "1")
        caps = json.loads(body)["result"]
        self.assertEqual(caps["schema"], "citadel-local-api/v1")
        self.assertEqual(caps, json.loads(self.post({"operation": "api-capabilities"}, **bearer)[2])["result"])
        self.assertIn("activity-feed", caps["operations"]["activity"])
        self.assertNotIn("import-file", {operation for group in caps["operations"].values() for operation in group})
        self.assertEqual(caps["endpoints"]["events"]["method"], "POST")
        self.assertEqual(caps["limits"]["request_bytes"], 524288)
        operations = "/api/v1/operations"
        error(self.request("POST", operations, "{", **{"Content-Type": "application/json", **bearer}),
              400, "invalid_request")
        error(self.request("POST", operations, b"x" * 524289, **{"Content-Type": "application/json", **bearer}),
              413, "request_too_large")
        error(self.post({"operation": "vault-list"}, **{"Content-Type": "text/plain", **bearer}),
              415, "unsupported_media_type")
        error(self.post({"operation": "inspect", "vault": 42}, **bearer), 400, "invalid_request")
        error(self.post({"operation": "import-file"}, **bearer), 403, "operation_unavailable")
        with (Path(self.tmp.name) / ".api-request.lock").open("a+b") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
            error(self.post({"operation": "vault-list"}, **bearer), 429, "busy")
        throttled = None
        for _ in range(caps["limits"]["burst"] * 3):
            attempt = self.get(path, **bearer)
            if attempt[0] == 429:
                throttled = attempt
                break
        self.assertIsNotNone(throttled)
        error(throttled, 429, "rate_limited")
        self.assertEqual(header(throttled[1], "retry-after"), "1")
        self.assertEqual(self.post({"operation": "protection-status"}, **bearer)[0], 200)
        time.sleep(1)
        self.assertEqual(self.get(path, **bearer)[0], 200)

    def test_admission_waits_for_one_slot_and_preserves_protection(self):
        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic search admission passphrase"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Search admission fixture")["vault"]
        access["compartment"] = call("compartment-create", name="Search scope")["id"]
        record = call("import-text", title="Search original", source="Unique calibration reference")["id"]
        search = {"operation": "search", "query": "calibration reference", **access}
        gate_path = Path(self.tmp.name) / ".api-request.lock"
        waiter_path = gate_path.with_suffix(".lock.waiter")

        with ThreadPoolExecutor(max_workers=1) as executor:
            with gate_path.open("r+b") as gate:
                fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
                waiting = executor.submit(self.post, search, **bearer)
                deadline = time.monotonic() + 2
                # Previous operations already created the file. Check who holds its lock.
                slot_occupied = False
                with waiter_path.open("r+b") as slot:
                    while not waiting.done() and time.monotonic() < deadline:
                        try:
                            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            slot_occupied = True
                            break
                        fcntl.flock(slot, fcntl.LOCK_UN)
                        time.sleep(0.005)
                self.assertTrue(slot_occupied, "search did not enter the protected wait slot")
                status, headers, body = self.post({"operation": "vault-list"}, **bearer)
                self.assertEqual((status, json.loads(body)["code"]), (429, "busy"))
                self.assertEqual(header(headers, "retry-after"), "1")
                self.assertFalse(call("protection-status")["offline"])
                self.assertFalse(waiting.done(), "protection status blocked the pending search")
            status, _, body = waiting.result(timeout=5)
            self.assertEqual(status, 200, body)
            self.assertEqual([item["id"] for item in json.loads(body)["result"]["hits"]], [record])

        with gate_path.open("r+b") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
            status, headers, body = self.post(search, **bearer)
        self.assertEqual((status, json.loads(body)["code"]), (429, "busy"))
        self.assertEqual(header(headers, "retry-after"), "1")
        self.assertEqual([item["id"] for item in call("search", query=search["query"])["hits"]], [record])

        with waiter_path.open("r+b") as slot:
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
            status, _, body = self.post(search, **bearer)
            self.assertEqual((status, json.loads(body)["code"]), (429, "busy"))
            self.assertTrue(call("vault-lockdown", confirmed=True)["locked"])
        status, _, body = self.post(search, **bearer)
        self.assertEqual((status, json.loads(body)["code"]), (403, "authorization_required"))

    def test_local_api_information_and_scoped_event_replay(self):
        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic api event passphrase"}

        def call(operation, expected=200, **fields):
            status, _, response = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, expected, response)
            return json.loads(response).get("result")

        access["vault"] = call("vault-create", name="Scoped API fixture")["vault"]
        selected = call("compartment-create", name="Selected history", classification=0)["id"]
        outside = call("compartment-create", name="Outside history", classification=2)["id"]
        first = call("record-add", compartment=selected, kind="note", title="First note")["id"]
        private = call("record-add", compartment=outside, kind="note", title="Outside note")["id"]
        second = call("record-add", compartment=selected, kind="note", title="Second note")["id"]
        schema = call("model-schema")
        self.assertIn("authorization", schema["model_read"])
        one = call("model-list", compartment=selected, type="note", offset=0, limit=1)
        two = call("model-list", compartment=selected, type="note", offset=1, limit=1)
        self.assertEqual({one["items"][0]["id"], two["items"][0]["id"]}, {first, second})
        self.assertEqual(call("model-read", compartment=selected, type="policy")["access_policy"]["classification_floor"], 0)
        self.assertEqual(call("automation-list", compartment=selected)["automations"], [])
        renamed = call("vault-rename", name="Renamed fixture")
        self.assertEqual(renamed["name"], "Renamed fixture")
        call("model-read", compartment=selected, type="note", id=private, expected=400)

        body = {**access, "compartment": selected, "limit": 2}
        status, headers, stream = self.post(body, path="/api/v1/events", **bearer)
        self.assertEqual(status, 200, stream)
        self.assertIn("text/event-stream", header(headers, "content-type"))
        self.assertEqual(header(headers, "cache-control"), "no-store")
        data = [json.loads(line[6:]) for line in stream.decode().splitlines() if line.startswith("data: ")]
        self.assertEqual([item["cursor"] for item in data[:-1]], [1, 2])
        self.assertEqual(data[1]["subject"], first)
        self.assertEqual(data[-1], {"compartment": selected, "next_cursor": 2, "has_more": True})
        replay = call("activity-feed", compartment=selected, after=2, limit=2)
        self.assertEqual([item["subject"] for item in replay["events"]], [second])
        self.assertEqual(replay["next_cursor"], 3)
        self.assertFalse(replay["has_more"])
        self.assertNotIn(private, stream.decode() + json.dumps(replay))
        tail = call("activity-feed", compartment=selected, tail=True, limit=1)
        self.assertEqual(tail["events"], replay["events"])
        call("activity-feed", compartment=selected, after=1, tail=True, expected=400)
        call("activity-feed", compartment=selected, after=999, expected=400)
        self.assertEqual(self.post(body, path="/api/v1/events")[0], 403)
        call("compartment-lock", compartment=selected)
        self.assertEqual(self.post(body, path="/api/v1/events", **bearer)[0], 400)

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
        self.assertEqual(self.get("/api/v1/capabilities", **bearer)[0], 403)
        self.assertEqual(self.post(auth, path="/api/v1/events", **bearer)[0], 403)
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

    def test_command_center_overview_projects_only_selected_compartment(self):
        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic scoped overview passphrase"}

        def result(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = result("vault-create", name="Synthetic scope fixture")["vault"]
        public = result("compartment-create", name="Research", classification=0)["id"]
        restricted = result("compartment-create", name="Restricted evidence", classification=3)["id"]
        document = result("import-text", compartment=public, title="Selected title", source="Sampled material")
        result("import-text", compartment=restricted, title="Other scope title", source="Other scope original")

        def cli(operation, **fields):
            request = {"operation": operation, **access, **fields}
            response = subprocess.run([REPO / "citadel", "request"], text=True, capture_output=True, check=True,
                                      input=json.dumps(request) + "\n",
                                      env={**os.environ, "CITADEL_HOME": self.tmp.name})
            return json.loads(response.stdout)["result"]

        ticket = cli("export-propose", compartment=public, id=document["id"], destination="local-stdout")
        cli("automation-create", compartment=public, workflow="duplicate-detection", name="Real due workflow",
            interval_ms=60000, start_ms=int(time.time() * 1000), enabled=True, confirmed=True)
        overview = result("workstation-overview", compartment=public)
        self.assertEqual(overview["compartment"]["total"], 1)
        self.assertEqual(overview["compartment"]["original_bytes"], len("Sampled material"))
        self.assertEqual(overview["compartment"]["recent"][0]["title"], "Selected title")
        self.assertEqual(overview["compartment"]["pending_count"], 1)
        self.assertEqual(overview["compartment"]["pending"][0]["id"], ticket["id"])
        self.assertNotIn("preview", overview["compartment"]["pending"][0])
        self.assertNotIn("destination", overview["compartment"]["pending"][0])
        self.assertEqual(overview["compartment"]["workflows_due"], 1)
        self.assertEqual(overview["compartment"]["workflows"][0]["name"], "Real due workflow")
        self.assertNotIn("Other scope", json.dumps(overview))
        self.assertIsNone(result("workstation-overview")["compartment"])
        inspected = result("inspect", compartment=public, id=document["id"], include_model=True)
        self.assertEqual(inspected["model"]["content_class"], "derived")
        self.assertEqual(inspected["model"]["provenance"]["origin"], "operator-import")
        self.assertEqual(set(result("courier-identity")), {"destination", "signing_key"})
        result("compartment-lock", compartment=restricted)
        query = {"operation": "workstation-overview", "compartment": restricted, **access}
        self.assertEqual(self.post(query, **bearer)[0], 400)
        self.assertEqual(self.post(query)[0], 403)

    def test_dashboard_configuration_is_revisioned_and_compartment_scoped(self):
        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic dashboard isolation passphrase"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        def overview(compartment):
            return call("workstation-overview", compartment=compartment, include_dashboard=True)

        access["vault"] = call("vault-create", name="Dashboard fixture")["vault"]
        selected = call("compartment-create", name="Dashboard owner", classification=0)["id"]
        other = call("compartment-create", name="Another compartment", classification=3)["id"]
        call("import-text", compartment=selected, title="Selected document", source="Selected contents")
        call("import-text", compartment=other, title="Other document", source="Other contents")
        dashboard = overview(selected)["compartment"]["dashboard"]
        layout = dashboard["layout"]
        self.assertEqual([preset["id"] for preset in layout["presets"]], [
            "operations", "research", "analyst", "intelligence-board", "vault-management",
            "security", "mission-control", "minimal",
        ])
        self.assertEqual((layout["active"], layout["revision"]), ("operations", 0))
        self.assertEqual([item["title"] for item in dashboard["records"]["document"]], ["Selected document"])
        self.assertNotIn("dashboard", call("workstation-overview", compartment=selected)["compartment"])
        panels = [{"id": "notes", "width": "full"}, {"id": "documents", "width": "half"}]
        change = {"compartment": selected, "action": "save", "expected_revision": 0,
                  "name": "Custom scoped layout", "panels": panels}
        changed = call("dashboard-save", **change)
        saved_id = changed["active"]
        self.assertEqual(changed["custom"], [{"id": saved_id, "name": change["name"], "panels": panels}])
        self.assertEqual(changed["revision"], 1)
        self.assertEqual(overview(selected)["compartment"]["dashboard"]["layout"], changed)
        self.assertEqual(overview(other)["compartment"]["dashboard"]["layout"], layout)

        protected = {"operation": "dashboard-save", **access, **change}
        self.assertEqual(self.post(protected)[0], 403)
        for invalid in [
            {},
            {"expected_revision": 1, "panels": [panels[0], panels[0]]},
            {"expected_revision": 1, "panels": [{"id": "arbitrary", "width": "full"}]},
            {"expected_revision": 1, "panels": [{"id": "notes", "width": "other"}]},
            {"compartment": other, "action": "activate", "id": saved_id},
            {"compartment": other, "id": saved_id},
        ]:
            self.assertEqual(self.post({**protected, **invalid}, **bearer)[0], 400, invalid)
        self.assertEqual(overview(selected)["compartment"]["dashboard"]["layout"], changed)

        initial = overview(selected)
        self.assertIsNone(initial["vault"]["last_backup"])
        target = Path(self.tmp.name) / "completed-snapshot"
        target.mkdir(mode=0o700)
        response = subprocess.run([REPO / "citadel", "request"], text=True, capture_output=True,
                                  input=json.dumps({"operation": "backup-create", **access,
                                                    "destination": str(target)}) + "\n",
                                  env={**os.environ, "CITADEL_HOME": self.tmp.name})
        self.assertEqual(response.returncode, 0, response.stdout + response.stderr)
        receipt = json.loads(response.stdout)["result"]
        self.assertTrue(receipt["status_recorded"])
        last_backup = overview(selected)["vault"]["last_backup"]
        self.assertEqual(last_backup["snapshot_id"], receipt["snapshot_id"])
        self.assertEqual(last_backup["ciphertext_bytes"], receipt["ciphertext_bytes"])
        self.assertGreater(last_backup["completed_ms"], 0)
        self.assertEqual(set(last_backup), {"snapshot_id", "ciphertext_bytes", "completed_ms"})

        call("compartment-lock", compartment=selected)
        self.assertEqual(self.post({**protected, "expected_revision": 1}, **bearer)[0], 400)

    def test_reporting_templates_review_export_and_schedule(self):
        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic reporting fixture passphrase"}

        def call(operation, expected=200, **fields):
            status, _, response = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, expected, response)
            return json.loads(response).get("result")

        def cli(operation, compartment, success=True, **fields):
            request = {"operation": operation, **access, "compartment": compartment, **fields}
            result = subprocess.run([REPO / "citadel", "request"], text=True, capture_output=True,
                                    input=json.dumps(request) + "\n",
                                    env={**os.environ, "CITADEL_HOME": self.tmp.name})
            self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
            return json.loads(result.stdout).get("result")

        access["vault"] = call("vault-create", name="Reporting fixture")["vault"]
        scope = call("compartment-create", name="Report scope", classification=0)["id"]
        other = call("compartment-create", name="Other scope", classification=0)["id"]
        doc = call("import-text", compartment=scope, title="<img src=https://example.invalid/test> Café Ω 測量",
                   source="The reference measured 42.", classification=0)
        alternative = call("import-text", compartment=scope, title="Second evidence", source="Measurement 43.", classification=0)
        call("import-text", compartment=other, title="Hidden outside source", source="Outside text", classification=3)
        claim = call("record-add", compartment=scope, kind="claim", title="Evidence differs", classification=0,
                     details={"support": [doc["id"]], "contradiction": [alternative["id"]]})
        call("record-add", compartment=scope, kind="gap", title="Pending observation", classification=0)
        index = call("reports", compartment=scope)
        self.assertEqual({item["type"] for item in index["templates"]}, {
            "daily", "weekly", "mission", "evidence", "gaps", "collection", "corroboration",
            "contradictions", "security", "activity", "integrity", "overwatch",
        })
        reports = {}
        for item in index["templates"]:
            kind = item["type"]
            created = call("report-create", compartment=scope, type=kind,
                           title="=SUM(1,2)" if kind == "daily" else item["title"])
            stored = call("inspect", compartment=scope, id=created["id"], include_model=True)
            self.assertEqual(stored["report_review"]["state"], "draft")
            self.assertEqual(stored["model"]["provenance"]["origin"], "deterministic-intelligence-report")
            self.assertNotIn("Hidden outside source", json.dumps(stored))
            reports[kind] = stored
        self.assertEqual(reports["contradictions"]["details"]["report"]["assessment"]["assessments"][0]["id"], claim["id"])
        self.assertGreater(reports["evidence"]["details"]["report"]["integrity"]["verified_originals"][0]["bytes"], 0)
        self.assertTrue(reports["activity"]["details"]["report"]["ledger"]["verified"])
        self.assertEqual(reports["overwatch"]["details"]["report"]["eligible"], 0)
        report = reports["daily"]["id"]
        call("inspect", compartment=other, id=report, expected=400)
        call("report-review", compartment=scope, id=report, state="approved", expected_revision=0, confirmed=True, expected=400)
        cli("report-export-propose", scope, id=report, format="json", destination="local-stdout", success=False)
        cli("report-export-propose", scope, id=report, format="pdf", destination="local-stdout", success=False)
        cli("export-propose", scope, id=report, destination="local-stdout", success=False)
        selection = [{"id": report}, *({"id": item} for item in reports["daily"]["refs"])]
        cli("courier-bundle-propose", scope, selection=selection, destination="local-stdout", success=False)
        self.assertEqual(call("report-review", compartment=scope, id=report, state="in-review", expected_revision=0,
                              confirmed=True)["revision"], 1)
        call("report-review", compartment=scope, id=report, state="approved", expected_revision=0, confirmed=True, expected=400)
        call("report-review", compartment=scope, id=report, state="approved", expected_revision=1, confirmed=True)

        for format in ["markdown", "json", "csv", "html", "pdf"]:
            ticket = cli("report-export-propose", scope, id=report, format=format, destination="local-stdout")
            approval = {"id": ticket["id"], "sha256": ticket["sha256"], "format": format, "destination": "local-stdout"}
            proof = cli("report-export-approve", scope, **{**approval, "format": "other"}, success=False)
            self.assertIsNone(proof)
            if format == "pdf":
                encoded_digest = hashlib.sha256(ticket["preview"].encode()).hexdigest()
                cli("report-export-approve", scope, **{**approval, "sha256": encoded_digest}, success=False)
            exported = cli("report-export-approve", scope, **approval)
            self.assertEqual(exported["payload"], ticket["preview"])
            cli("report-export-approve", scope, **approval, success=False)
            if format == "html":
                self.assertNotIn("<img src=", exported["payload"])
            if format == "csv":
                self.assertIn("""title,"'=SUM(1,2)" """.strip(), exported["payload"])
            if format == "json":
                self.assertEqual(json.loads(exported["payload"])["id"], report)
            if format == "markdown":
                self.assertIn("## Executive summary", exported["payload"])
            if format == "pdf":
                self.assertEqual((ticket["encoding"], exported["media_type"]), ("base64", "application/pdf"))
                pdf_bytes = base64.b64decode(exported["payload"], validate=True)
                self.assertEqual(exported["sha256"], hashlib.sha256(pdf_bytes).hexdigest())
                self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
                self.assertNotIn(b"/Annots", pdf_bytes)
                imported_pdf = call("import-selected-file", compartment=scope, title="Exported PDF copy",
                                    filename="report.pdf", source=exported["payload"])
                document = call("inspect", compartment=scope, id=imported_pdf["id"])
                self.assertIn("Executive summary", document["body"])
                self.assertIn("=SUM(1,2)", document["body"])
                self.assertIn("Café Ω 測量", document["body"])
                self.assertNotIn("Hidden outside source", document["body"])
                self.assertEqual(document["object"]["sha256"], exported["sha256"])
                search = {"query": "Café Ω 測量", "document_type": "pdf"}
                matches = call("search", compartment=scope, **search)["hits"]
                self.assertEqual([hit["id"] for hit in matches], [imported_pdf["id"]])
                source = matches[0]["source"]
                self.assertEqual(source["original_sha256"], exported["sha256"])
                segment = next(part for part in document["details"]["processing"]["segments"]
                               if part["part"] == source["part"])
                self.assertEqual(source["part_sha256"], segment["sha256"])
                start = segment["start"] + source["part_start"]
                end = segment["start"] + source["part_end"]
                original_excerpt = document["body"][start:end]
                self.assertIn(search["query"], original_excerpt)
                self.assertEqual(call("search", compartment=other, **search)["hits"], [])
        ticket = cli("report-export-propose", scope, id=report, format="json", destination="local-stdout")
        pdf_ticket = cli("report-export-propose", scope, id=report, format="pdf", destination="local-stdout")
        bundle_ticket = cli("courier-bundle-propose", scope, selection=selection, destination="local-stdout")
        bundle = cli("courier-bundle-export", scope, id=bundle_ticket["id"], sha256=bundle_ticket["sha256"],
                     selection=selection, destination="local-stdout", confirmed=True,
                     package_passphrase="synthetic report courier package")
        self.assertIn("package", bundle)
        for state, revision in [("in-review", 2), ("approved", 3)]:
            call("report-review", compartment=scope, id=report, state=state, expected_revision=revision, confirmed=True)
        cli("report-export-approve", scope, id=ticket["id"], sha256=ticket["sha256"],
            format="json", destination="local-stdout", success=False)
        cli("report-export-approve", scope, id=pdf_ticket["id"], sha256=pdf_ticket["sha256"],
            format="pdf", destination="local-stdout", success=False)
        successor = call("report-create", compartment=scope, type="daily", title="Successor", previous=report)
        call("record-revise", compartment=scope, id=report, title="Ordinary revision", expected=400)
        revised = call("inspect", compartment=scope, id=successor["id"], include_model=True)
        self.assertEqual(revised["model"]["revision"]["previous_version_id"], report)
        self.assertEqual(revised["report_review"]["state"], "draft")
        protected = call("report-create", compartment=scope, type="daily", title="Confidential report", classification=3)
        for state, revision in [("in-review", 0), ("approved", 1)]:
            call("report-review", compartment=scope, id=protected["id"], state=state, expected_revision=revision, confirmed=True)
        cli("report-export-propose", scope, id=protected["id"], format="json", destination="local-stdout", success=False)
        cli("report-export-propose", scope, id=protected["id"], format="pdf", destination="local-stdout", success=False)
        schedule = call("report-schedule", compartment=scope, name="Scheduled digest", enabled=True, confirmed=True,
                        interval_ms=86400000, start_ms=int(time.time() * 1000), input={"type": "daily", "title": "Scheduled output"})
        receipt = cli("automation-run", scope, id=schedule["id"], confirmed=True)
        self.assertEqual(receipt["status"], "completed")
        self.assertEqual(call("inspect", compartment=scope, id=receipt["receipt"]["result"]["id"])["title"], "Scheduled output")
        call("report-schedule", compartment=scope, expected=400, name="Unsafe report", confirmed=True,
             interval_ms=86400000, input={"type": "daily", "draft": "external"})

        long_scope = call("compartment-create", name="Long report source", classification=0)["id"]
        call("import-selected-files", compartment=long_scope, files=[
            {"filename": f"reading-{i}.txt", "title": f"Evidence {i} " + "Traceable measurement record " * 5,
             "source": base64.b64encode(f"Synthetic reading {i}.".encode()).decode("ascii")}
            for i in range(12)
        ])
        long_report = call("report-create", compartment=long_scope, type="collection", title="Long PDF report")["id"]
        for state, revision in [("in-review", 0), ("approved", 1)]:
            call("report-review", compartment=long_scope, id=long_report, state=state,
                 expected_revision=revision, confirmed=True)
        ticket = cli("report-export-propose", long_scope, id=long_report, format="pdf", destination="local-stdout")
        long_pdf = cli("report-export-approve", long_scope, id=ticket["id"], sha256=ticket["sha256"],
                       format="pdf", destination="local-stdout")
        self.assertEqual(ticket["preview"], long_pdf["payload"])
        imported = call("import-selected-file", compartment=long_scope, title="Long PDF copy", filename="long.pdf",
                        source=long_pdf["payload"])
        pages = call("document-preview", compartment=long_scope, id=imported["id"], page=2)
        self.assertGreaterEqual(pages["pages"], 2)
        extracted = call("inspect", compartment=long_scope, id=imported["id"])["body"]
        self.assertIn("Long PDF report", extracted)
        self.assertIn("citadel-report/v1", extracted)
        print("Scoped report review, PDF authorization, and scheduled generation verified")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_diagnostics_history_is_compartment_scoped(self):
        from playwright.sync_api import expect, sync_playwright

        access = {"passphrase": "synthetic diagnostic history passphrase"}
        bearer = {"Authorization": "Bearer " + self.token}

        def call(operation, **fields):
            status, _, response = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, response)
            return json.loads(response)["result"]

        access["vault"] = call("vault-create", name="Diagnostic history vault")["vault"]
        first = call("compartment-create", name="First diagnostics scope", classification=1)["id"]
        second = call("compartment-create", name="Second diagnostics scope", classification=1)["id"]
        canary = "Synthetic private diagnostic canary"
        original = call("import-text", compartment=first, title=canary, source=canary, classification=1)
        prior = call("diagnostics-check", compartment=first, confirmed=True)

        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 850})
            self.open_workstation(page)
            expect(page.locator("#access")).not_to_have_attribute("inert", "")
            page.locator("#vault").select_option(access["vault"])
            page.locator("#passphrase").fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(first)
            page.locator('nav button[data-view="diagnostics"]').click()
            title = page.get_by_role("heading", name="Diagnostic check history")
            rows = page.locator("#results ol li")
            expect(title).to_be_visible()
            expect(page.get_by_text("Verify an encrypted backup.", exact=True)).to_be_visible()
            expect(rows).to_have_count(1)
            self.assertEqual(rows.first.locator("time").evaluate("node => Date.parse(node.dateTime)"),
                             prior["timestamp_ms"])
            expect(rows.first).to_contain_text("Verified")
            with operation_response(page, "diagnostics-check") as refreshed:
                page.get_by_role("button", name="Run scoped checks").click()
            self.assertEqual(refreshed.value.status, 200)
            expect(rows).to_have_count(2)
            times = rows.locator("time").evaluate_all("nodes => nodes.map(node => Date.parse(node.dateTime))")
            self.assertGreater(times[0], times[1])

            support = page.locator("#results pre")
            page.get_by_role("button", name="Show support report").click()
            expect(support).to_be_visible()
            safe_text = support.inner_text()
            self.assertEqual(json.loads(safe_text), {
                "schema": "citadel-support/v1", "runtime": "Kujo 1.10.0", "transport": "local-loopback",
                "checks": {"index": "verified", "evidence": "verified", "ledger": "verified"},
            })
            for private in (canary, original["id"], access["vault"], first, access["passphrase"]):
                self.assertNotIn(private, safe_text)
            for width in (320, 390):
                page.set_viewport_size({"width": width, "height": 850})
                dimensions = support.evaluate("node => [node.clientWidth, node.scrollWidth]")
                self.assertLessEqual(dimensions[1], dimensions[0], (width, dimensions))
                self.assertEqual(support.text_content(), safe_text)
                print(f"Support report at {width}px: client {dimensions[0]}px, content {dimensions[1]}px")
            page.set_viewport_size({"width": 1280, "height": 850})

            page.locator("#compartment").select_option(second)
            expect(page.get_by_text("No checks recorded for this compartment.")).to_be_visible()
            expect(rows).to_have_count(0)
            expect(support).to_have_count(0)
            page.get_by_role("button", name="Show support report").click()
            expect(support).to_be_visible()
            self.assertEqual(json.loads(support.inner_text())["checks"], {})
            page.locator("#compartment").select_option(first)
            expect(rows).to_have_count(2)
            page.get_by_role("button", name="Show support report").click()
            expect(support).to_be_visible()
            page.locator("#lock").click()
            expect(title).to_have_count(0)
            expect(rows).to_have_count(0)
            expect(support).to_have_count(0)
            browser.close()
        print("Chromium verified scoped diagnostic history, safe support report and lock cleanup")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_persistent_profile_excludes_protected_canaries(self):
        from playwright.sync_api import expect, sync_playwright

        access = {"passphrase": "velum39 synthetic browser passphrase"}
        bearer = {"Authorization": "Bearer " + self.token}

        def call(operation, **fields):
            status, _, response = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, response)
            return json.loads(response)["result"]

        access["vault"] = call("vault-create", name="Persistent browser fixture")["vault"]
        scope = call("compartment-create", name="Protected browser evidence", classification=2)["id"]
        title = "Vesper72 protected title marker"
        body = "Quillon68 private original body marker."
        call("import-text", compartment=scope, title=title, source=body, classification=2)

        with tempfile.TemporaryDirectory(prefix="citadel-browser-profile-") as profile:
            with sync_playwright() as runtime:
                context = runtime.chromium.launch_persistent_context(profile, executable_path=str(CHROME),
                    headless=True, viewport={"width": 1280, "height": 850},
                    args=["--disable-background-networking"])
                page = context.pages[0]
                page.goto(self.url)
                expect(page.locator("#vault-access")).to_be_hidden()
                page.locator("#access-code").fill("A" * 43)
                page.locator("#connect button").click()
                expect(page.locator("#notice")).to_have_text("Citadel rejected the listener access code.")
                expect(page.locator("#access-code")).to_have_value("")
                page.locator("#access-code").fill(self.token)
                page.locator("#connect button").click()
                expect(page.locator("#vault-access")).to_be_visible()
                self.assertEqual(page.url, self.url)
                expect(page.locator("#access-code")).to_have_value("")
                expect(page.locator("#access")).not_to_have_attribute("inert", "")
                page.locator("#vault").select_option(access["vault"])
                page.locator("#passphrase").fill(access["passphrase"])
                page.get_by_role("button", name="Unlock vault").click()
                page.locator("#compartment").select_option(scope)
                page.locator('nav button[data-view="documents"]').click()
                with operation_response(page, "inspect") as inspected:
                    page.get_by_role("button", name=title, exact=True).click()
                self.assertEqual(inspected.value.headers["cache-control"], "no-store")
                expect(page.get_by_role("region", name="Extracted document text")).to_contain_text(body)
                stores = page.evaluate("""async () => ({local: Object.keys(localStorage),
                    session: Object.keys(sessionStorage), caches: await caches.keys(),
                    databases: await indexedDB.databases(),
                    serviceWorkers: (await navigator.serviceWorker.getRegistrations()).length})""")
                self.assertTrue(set(stores.pop("local")) <= {"citadel-density", "citadel-motion"})
                self.assertEqual(stores, {"session": [], "caches": [], "databases": [], "serviceWorkers": 0})
                page.locator("#lock").click()
                expect(page.get_by_text(body, exact=True)).to_have_count(0)
                expect(page.get_by_role("heading", name=title)).to_have_count(0)
                page.reload()
                expect(page.locator("#connect")).to_be_visible()
                expect(page.locator("#access-code")).to_have_value("")
                context.close()

            browser_files = [path for path in Path(profile).rglob("*") if not path.is_symlink() and path.is_file()]
            self.assertTrue(any(path.name == "History" for path in browser_files))
            canaries = {name: [value.encode(codec) for codec in ("utf-8", "utf-16-le", "utf-16-be")]
                        for name, value in {"title": title, "body": body, "passphrase": access["passphrase"],
                                            "listener token": self.token}.items()}
            for path in browser_files:
                contents = path.read_bytes()
                for name, encoded in canaries.items():
                    self.assertFalse(any(value in contents for value in encoded),
                                     (name, str(path.relative_to(profile))))
        print("Chromium verified no-store, lock cleanup and a canary-free persisted browser profile")

    def test_document_examination_annotations_and_raster_are_scoped(self):
        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic examination fixture passphrase"}

        def call(operation, expected=200, **fields):
            status, headers, response = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, expected, response)
            self.assertEqual(header(headers, "cache-control"), "no-store")
            return json.loads(response).get("result")

        access["vault"] = call("vault-create", name="Examination fixture")["vault"]
        scope = call("compartment-create", name="Document review", classification=0)["id"]
        other = call("compartment-create", name="Separate sources", classification=2)["id"]
        source = "😀 signal\nEntity: Harbor Valve\nClaim: The valve was open.\nRiver Station measured 42 units."
        root = call("import-text", compartment=scope, title="Observed valve", source=source, classification=2)["id"]
        sibling = call("import-text", compartment=scope, title="Companion evidence", source="Second observation")["id"]
        claim = call("record-add", compartment=scope, kind="claim", title="Linked claim",
                     refs=[root, sibling])["id"]
        claim_record = call("inspect", compartment=scope, id=claim, include_examination=True)
        self.assertNotIn("examination", claim_record)
        call("record-add", compartment=scope, kind="note", title="Ordinary note", refs=[root],
             details={"annotation": {"document": root, "quote": "untrusted marker"}})
        future = call("import-text", compartment=scope, title="Valve revision", source="Entity: Harbor Valve",
                      previous_revision=root)["id"]
        matched = call("records", compartment=scope, kind="document", title_contains="  vALVe  ", limit=1)
        self.assertEqual((matched["total"], matched["title_contains"]), (2, "  vALVe  "))
        remaining = call("records", compartment=scope, kind="document", title_contains="valve", offset=1, limit=1)
        self.assertEqual({matched["records"][0]["id"], remaining["records"][0]["id"]}, {root, future})
        self.assertEqual(call("records", compartment=scope, kind="document", title_contains="station")["records"], [])
        self.assertEqual(call("records", compartment=other, kind="document", title_contains="valve")["total"], 0)
        for invalid_title in (True, "x" * 181):
            call("records", compartment=scope, kind="document", title_contains=invalid_title, expected=400)
        annotation = call("document-annotate", compartment=scope, id=root, title="Initial symbol",
                          body="Check the signal marker.", start=0, end=1)
        self.assertEqual(annotation["classification"], 2)
        for invalid in [{"start": 0}, {"start": -1, "end": 1}, {"start": 5, "end": 4}]:
            call("document-annotate", compartment=scope, id=root, title="Bad selection", body="Rejected",
                 expected=400, **invalid)
        call("document-annotate", compartment=other, id=root, title="Outside scope", body="Rejected", expected=400)
        call("inspect", compartment=other, id=root, include_examination=True, expected=400)
        self.assertNotIn("examination", call("inspect", compartment=scope, id=root))
        examined = call("inspect", compartment=scope, id=root, include_examination=True)
        evidence = examined["examination"]
        self.assertEqual(evidence["extracted"]["entities"], [
            {"text": "Harbor Valve", "line": 2, "rule": "explicit"},
            {"text": "River Station", "line": 4, "rule": "name-candidate"},
        ])
        self.assertEqual(evidence["extracted"]["claims"], [
            {"text": "The valve was open.", "line": 3, "rule": "explicit"},
            {"text": "River Station measured 42 units.", "line": 4, "rule": "verbatim-candidate"},
        ])
        self.assertEqual(evidence["groups"]["annotations"][0]["id"], annotation["id"])
        self.assertEqual(evidence["groups"]["annotations"][0]["location"]["quote"], "😀")
        self.assertEqual(evidence["groups"]["claims"][0]["id"], claim)
        self.assertEqual(evidence["groups"]["evidence"][0]["id"], sibling)
        self.assertEqual([item["id"] for item in evidence["versions"]["records"]], [root, future])
        self.assertEqual(examined["details"]["processing"]["source_sha256"], examined["object"]["sha256"])
        self.assertEqual(call("inspect", compartment=scope, id=annotation["id"], include_model=True)
                         ["model"]["provenance"]["origin"], "operator-document-annotation")
        self.assertNotIn("annotations", call("inspect", compartment=scope, id=future,
                                             include_examination=True)["examination"]["groups"])
        image = base64.b64encode(raster_fixture()).decode("ascii")
        pixels = call("import-selected-file", compartment=scope, title="Raster exhibit",
                      filename="raster.png", source=image)["id"]
        self.assertEqual(call("document-preview", compartment=scope, id=pixels), {"type": "image/png", "encoded": image})
        normalized = call("document-preview", compartment=scope, id=pixels, rendered=True)
        self.assertTrue(normalized["rendered"])
        for width, expected in [(1200, 200), (8193, 400)]:
            wide = call("import-selected-file", compartment=scope, title=f"Wide fixture {width}",
                        filename="wide.png", source=base64.b64encode(raster_fixture(width, 64)).decode("ascii"))["id"]
            result = call("document-preview", compartment=scope, id=wide, rendered=True, expected=expected)
            if expected == 200:
                self.assertEqual(struct.unpack(">I", base64.b64decode(result["encoded"])[16:20])[0], 576)
        call("document-preview", compartment=other, id=pixels, expected=400)
        self.assertEqual(self.post({"operation": "document-preview", **access, "compartment": scope, "id": pixels})[0], 403)
        mislabeled = call("import-selected-file", compartment=scope, title="Mislabeled markup",
                          filename="invalid.png", source=base64.b64encode(b"<svg/>").decode("ascii"))["id"]
        call("document-preview", compartment=scope, id=mislabeled, expected=400)
        for extension in ("jpeg", "gif", "tiff"):
            data = convert_raster(self.tmp.name, extension)
            imported = call("import-selected-file", compartment=scope, title=extension,
                            filename=f"synthetic.{extension}", source=base64.b64encode(data).decode("ascii"))
            raster_id = imported["id"]
            rendered = call("document-preview", compartment=scope, id=raster_id)
            png = base64.b64decode(rendered["encoded"])
            self.assertEqual(rendered["type"], "image/png")
            self.assertTrue(rendered["rendered"])
            self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
            width, height = struct.unpack(">II", png[16:24])
            self.assertLessEqual(max(width, height), 576)
            self.assertAlmostEqual(width / height, 48 / 28, delta=0.05)
            self.assertTrue(call("evidence-verify", compartment=scope, id=raster_id)["verified"])
            call("document-preview", compartment=other, id=raster_id, expected=400)
            call("document-preview", compartment=scope, id=raster_id, page=1, expected=400)
        tiff_id = call("import-selected-file", compartment=scope, title="Two TIFF pages", filename="pages.tiff",
                       source=base64.b64encode(tiff_fixture()).decode("ascii"))["id"]
        default_tiff = call("document-preview", compartment=scope, id=tiff_id)
        for page in (1, 2):
            preview = call("document-preview", compartment=scope, id=tiff_id, image_page=page)
            self.assertEqual((preview["page"], preview["pages"], preview["rendered"]), (page, 2, True))
            width, height = struct.unpack(">II", base64.b64decode(preview["encoded"], validate=True)[16:24])
            self.assertEqual(width > height, page == 1)
            if page == 1:
                self.assertEqual(preview["encoded"], default_tiff["encoded"])
        for page in (0, 3, 129, "2", True):
            call("document-preview", compartment=scope, id=tiff_id, image_page=page, expected=400)
        call("document-preview", compartment=scope, id=tiff_id, image_page=1, page=1, expected=400)
        call("document-preview", compartment=scope, id=pixels, image_page=1, expected=400)
        call("document-preview", compartment=other, id=tiff_id, image_page=2, expected=400)
        self.assertTrue(call("evidence-verify", compartment=scope, id=tiff_id)["verified"])
        for pages, first_status, selected in [([(12, 8, 25), (8193, 2, 90)], 200, 2),
                                               ([(12, 8, 25)] * 129, 400, 128)]:
            limited = call("import-selected-file", compartment=scope, title="TIFF limits", filename="limits.tif",
                           source=base64.b64encode(tiff_fixture(pages)).decode("ascii"))["id"]
            call("document-preview", compartment=scope, id=limited, image_page=1, expected=first_status)
            call("document-preview", compartment=scope, id=limited, image_page=selected, expected=400)
        gif_id = call("import-selected-file", compartment=scope, title="GIF sequence", filename="sequence.gif",
                      source=base64.b64encode(gif_fixture()).decode("ascii"))["id"]
        default_gif = call("document-preview", compartment=scope, id=gif_id)
        renders = []
        for frame, duration in enumerate((400, 600, 150), 1):
            preview = call("document-preview", compartment=scope, id=gif_id, image_frame=frame)
            self.assertEqual((preview["frame"], preview["frames"], preview["rendered"]), (frame, 3, True))
            self.assertEqual(preview["duration_ms"], duration)
            png = base64.b64decode(preview["encoded"], validate=True)
            self.assertEqual(struct.unpack(">II", png[16:24]), (12, 8))
            renders.append(preview["encoded"])
        self.assertEqual(renders[0], default_gif["encoded"])
        self.assertEqual(len(set(renders)), 3)
        for invalid in (0, 4, 129, "2", True):
            call("document-preview", compartment=scope, id=gif_id, image_frame=invalid, expected=400)
        call("document-preview", compartment=scope, id=gif_id, image_frame=2, image_page=2, expected=400)
        call("document-preview", compartment=scope, id=pixels, image_frame=1, expected=400)
        call("document-preview", compartment=other, id=gif_id, image_frame=2, expected=400)
        self.assertTrue(call("evidence-verify", compartment=scope, id=gif_id)["verified"])
        oversized_gif = call("import-selected-file", compartment=scope, title="Oversized GIF canvas",
                             filename="large.gif", source=base64.b64encode(gif_fixture(width=8193)).decode("ascii"))
        call("document-preview", compartment=scope, id=oversized_gif["id"], image_frame=2, expected=400)
        corrupt = call("import-selected-file", compartment=scope, title="Incomplete JPEG",
                       filename="incomplete.jpg", source="/9j/AA==")["id"]
        call("document-preview", compartment=scope, id=corrupt, expected=400)
        pdf = synthetic_pdf(["", ""], drawings=(b"1 0 0 rg 0 0 200 160 re f", b"0 0 1 rg 0 0 200 160 re f"),
                            rotations=(0, 90))
        pdf_id = call("import-selected-file", compartment=scope, title="PDF exhibit", filename="exhibit.pdf",
                      source=base64.b64encode(pdf).decode("ascii"))["id"]
        examined_pdf = call("inspect", compartment=scope, id=pdf_id, include_examination=True)
        self.assertTrue(examined_pdf["examination"]["pdf_preview"])
        for fields, expected_page, dimensions in (({}, 1, (576, 461)), ({"page": 2}, 2, (461, 576))):
            preview = call("document-preview", compartment=scope, id=pdf_id, **fields)
            data = base64.b64decode(preview["encoded"], validate=True)
            self.assertEqual((preview["type"], preview["page"], preview["pages"]), ("image/png", expected_page, 2))
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", data[16:24]), dimensions)
        for page in (0, 3, 65, "2", True):
            call("document-preview", compartment=scope, id=pdf_id, page=page, expected=400)
        call("document-preview", compartment=other, id=pdf_id, page=1, expected=400)
        self.assertEqual(self.post({"operation": "document-preview", **access, "compartment": scope, "id": pdf_id})[0], 403)
        call("compartment-lock", compartment=scope)
        call("document-preview", compartment=scope, id=pixels, expected=400)
        call("document-preview", compartment=scope, id=pdf_id, expected=400)
        call("document-preview", compartment=scope, id=tiff_id, image_page=2, expected=400)
        call("document-preview", compartment=scope, id=gif_id, image_frame=2, expected=400)

    def test_visualization_data_and_board_relationship_provenance(self):
        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic board and visualization passphrase"}

        def call(operation, expected=200, **fields):
            body = {"operation": operation, **access, **fields}
            status, _, response = self.post(body, **bearer)
            self.assertEqual(status, expected, response)
            return json.loads(response).get("result")

        access["vault"] = call("vault-create", name="Visualization fixture")["vault"]
        scope = call("compartment-create", name="Visualizations", classification=0)["id"]
        other = call("compartment-create", name="Private records", classification=1)["id"]
        first = call("import-text", compartment=scope, title="Supporting source", source="Fixture reported yes")["id"]
        second = call("import-text", compartment=scope, title="Contradicting source", source="Fixture reported no")["id"]
        outside = call("import-text", compartment=other, title="Excluded source", source="Outside payload")["id"]

        def record(kind, title, **fields):
            return call("record-add", compartment=scope, kind=kind, title=title, **fields)["id"]

        left = record("entity", "Sample alpha")
        right = record("entity", "Sample beta")
        relation = record("relationship", "Sample association", refs=[left, right],
                          details={"from": left, "to": right, "relation": "observed together"})
        claim = record("claim", "Sample disagreement",
                       details={"support": [first], "contradiction": [second], "confidence": "medium"})
        event = record("event", "Sample observation", refs=[first], details={"date": "2026-11-29"})
        mission = record("mission", "Review source checks", refs=[first, second])
        note = record("note", "Original note")
        revision = call("record-revise", compartment=scope, id=note, title="Amended note")["id"]

        def data(dataset, **fields):
            return call("visualization", compartment=scope, dataset=dataset, **fields)

        self.assertEqual({row["id"] for row in data("relationships")["nodes"]}, {left, right})
        self.assertEqual(data("relationships")["edges"][0]["record"]["id"], relation)
        self.assertEqual(data("relationships", record=left)["edges"][0]["to"], right)
        self.assertTrue(any(edge["from"] == claim and edge["to"] == first for edge in data("lineage")["edges"]))
        self.assertTrue(any(edge["from"] == first and edge["to"] == claim for edge in data("information-flow")["edges"]))
        self.assertEqual([(edge["from"], edge["to"]) for edge in data("versions")["edges"]], [(revision, note)])
        page = data("lineage", limit=1)
        self.assertEqual(page["page"]["items"], 1)
        all_links = []
        while True:
            self.assertLessEqual(len(page["nodes"]), 2)
            self.assertEqual(len(page["edges"]), 1)
            edge = page["edges"][0]
            all_links.append((edge["from"], edge["to"], edge["record"]["id"]))
            offset = page["page"]["next_offset"]
            if offset is None:
                break
            page = data("lineage", limit=1, offset=offset, revision=page["page"]["revision"])
        scoped_links = [(edge["from"], edge["to"], edge["record"]["id"])
                        for edge in data("lineage")["edges"]]
        self.assertEqual(all_links, scoped_links)
        data("lineage", limit=0, expected=400)
        data("lineage", limit=61, expected=400)
        data("lineage", limit=1, offset=1, expected=400)
        cursor = data("lineage", limit=1)["page"]["revision"]
        data("lineage", limit=1, offset=1, revision=cursor, record=first, expected=400)
        [reading] = data("corroboration")["rows"]
        self.assertEqual((reading["supporting"], reading["contradicting"], reading["shared"]), (1, 1, 0))
        self.assertEqual(data("contradictions")["rows"][0]["id"], claim)
        [confidence] = data("confidence")["rows"]
        self.assertEqual((confidence["label"], confidence["value"], confidence["sources"][0]["id"]), ("medium", 1, claim))
        [acquisition] = data("sources")["rows"]
        self.assertEqual((acquisition["label"], acquisition["value"]), ("pasted-text", 2))
        self.assertEqual({item["id"] for item in acquisition["sources"]}, {first, second})
        self.assertEqual(data("documents")["rows"][0]["value"], 2)
        self.assertEqual(data("storage")["rows"][0]["value"], len("Fixture reported yesFixture reported no"))
        self.assertEqual(sum(row["value"] for row in data("classification")["rows"]), 10)
        self.assertEqual(data("timeline")["rows"][0]["id"], event)
        self.assertEqual(data("timeline")["rows"][0]["source_count"], 1)
        self.assertEqual(data("missions")["rows"][0]["id"], mission)
        self.assertEqual(data("missions")["rows"][0]["sources"], 2)
        self.assertEqual(data("workflows")["rows"], [])
        self.assertEqual(data("authorizations")["rows"], [])
        data("lineage", record=outside, expected=400)
        data("unexpected", expected=400)

        def cli(operation, compartment=scope, **fields):
            body = {"operation": operation, **access, "compartment": compartment, **fields}
            response = subprocess.run([REPO / "citadel", "request"], text=True, capture_output=True,
                                      input=json.dumps(body) + "\n",
                                      env={**os.environ, "CITADEL_HOME": self.tmp.name})
            self.assertEqual(response.returncode, 0, response.stdout + response.stderr)
            return json.loads(response.stdout)["result"]

        cli("record-add", compartment=other, kind="note", title="Outside mutation")
        data("lineage", limit=1, offset=1, revision=cursor)
        extra = cli("record-add", kind="note", title="Graph refresh fixture", refs=[first])
        data("lineage", limit=1, offset=1, revision=cursor, expected=400)
        self.assertEqual(data("lineage", limit=1)["edges"][0]["record"]["id"], extra["id"])

        ticket = cli("export-propose", id=first, destination="local-stdout")
        cli("export-approve", id=ticket["id"], sha256=ticket["sha256"], destination="local-stdout")
        cli("export-propose", compartment=other, id=outside, destination="local-stdout")
        self.assertEqual([row["label"] for row in data("authorizations")["rows"]], ["export.consume", "export.propose"])
        job = cli("automation-create", name="Index check fixture", workflow="index-verify",
                  interval_ms=60000, start_ms=int(time.time() * 1000), enabled=True, confirmed=True)
        run = cli("automation-run", id=job["id"], confirmed=True)
        execution = data("workflows")["rows"][0]
        self.assertEqual((execution["label"], execution["detail"], execution["at_ms"]),
                         ("Index check fixture", "completed", run["receipt"]["finished_ms"]))
        cli("mission-brief", id=mission, title="Generated mission result")
        self.assertEqual(data("missions")["rows"][0]["briefings"], 1)

        initial = call("import-text", compartment=scope, title="Restricted parent", source="Before edit", classification=2)
        updated = call("import-text", compartment=scope, title="Revised original", source="After edit", classification=0,
                       previous_revision=initial["id"])
        proof = call("inspect", compartment=scope, id=updated["id"], include_model=True)
        self.assertEqual(proof["classification"], 2)
        self.assertEqual(proof["model"]["revision"]["previous_version_id"], initial["id"])
        self.assertEqual(proof["model"]["revision"]["ordinal"], 2)
        self.assertEqual(call("inspect", compartment=scope, id=initial["id"])["body"], "Before edit")
        self.assertEqual([(edge["from"], edge["to"]) for edge in data("versions", record=updated["id"])["edges"]],
                         [(updated["id"], initial["id"])])
        call("import-text", compartment=scope, title="Invalid parent", source="Outside revision",
             previous_revision=outside, expected=400)

        origin, target = "a" * 24, "b" * 24
        cards = [{"id": origin, "kind": "claim", "record": claim, "label": "Hypothesis under review", "x": 1, "y": 2},
                 {"id": target, "kind": "evidence", "record": first, "label": "Supporting exhibit", "x": 30, "y": 10}]
        fields = {"compartment": scope, "action": "save", "expected_revision": 0,
                  "name": "Scoped evidence board", "cards": cards,
                  "links": [{"from": origin, "to": target, "label": "Reviewer comparison"}]}
        call("board-save", **{**fields, "cards": [cards[0], {**cards[1], "record": outside}]}, expected=400)
        call("board-save", **{**fields, "cards": [cards[0], {**cards[1], "x": 81}]}, expected=400)
        saved = call("board-save", **fields)
        board_id = saved["id"]
        self.assertEqual(saved["evidence_links"], [{"from": origin, "to": target, "label": "Cites original"}])
        self.assertEqual(saved["links"], fields["links"])
        self.assertEqual(call("board-read", compartment=scope, id=board_id), saved)
        self.assertEqual(call("boards", compartment=other)["boards"], [])
        call("board-read", compartment=other, id=board_id, expected=400)
        call("board-save", **fields, id=board_id, expected=400)
        verified = call("board-verify-link", compartment=scope, id=board_id, **{"from": origin, "to": target})
        self.assertTrue(verified["original_verified"])
        call("board-verify-link", compartment=scope, id=board_id, expected=400, **{"from": target, "to": origin})
        call("compartment-lock", compartment=scope)
        call("board-read", compartment=scope, id=board_id, expected=400)
        call("compartment-unlock", compartment=scope)
        call("board-save", compartment=scope, id=board_id, action="delete", expected_revision=0, expected=400)
        deleted = call("board-save", compartment=scope, id=board_id, action="delete", expected_revision=1)
        self.assertEqual(deleted, {"boards": [], "revision": 2})
        call("board-read", compartment=scope, id=board_id, expected=400)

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
        other = subprocess.Popen([REPO / "citadel", "--json", "serve", str(port)], stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, env={**os.environ, "CITADEL_HOME": self.tmp.name})
        try:
            self.assertTrue(select.select([other.stdout], [], [], 15)[0])
            other_token = json.loads(other.stdout.readline())["result"]["access_code"]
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
    def test_browser_keyboard_task_flow_and_accessibility_tree(self):
        self.check_keyboard_task_flow(use_webkit=False)
        print("Keyboard task flow and Chrome accessibility tree verified")

    @unittest.skipUnless(os.environ.get("CITADEL_WEBKIT_TEST") == "1", "set CITADEL_WEBKIT_TEST=1")
    def test_webkit_keyboard_task_flow(self):
        self.check_keyboard_task_flow(use_webkit=True)
        print("WebKit keyboard task flow and accessible roles verified")

    def check_keyboard_task_flow(self, use_webkit):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        credentials = {"passphrase": "synthetic accessibility fixture passphrase"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **credentials, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        credentials["vault"] = call("vault-create", name="Keyboard fixture vault")["vault"]
        scope = call("compartment-create", name="Keyboard fixture compartment", classification=1)["id"]
        call("import-text", compartment=scope, title="Calibration record",
             source="Unique reference reading\n" + "Synthetic observation with independent provenance.\n" * 45)

        with sync_playwright() as runtime:
            browser = (runtime.webkit.launch(headless=True) if use_webkit
                       else runtime.chromium.launch(executable_path=str(CHROME), headless=True))
            page = browser.new_page(viewport={"width": 320, "height": 660}, reduced_motion="reduce")
            page.goto(self.url, wait_until="domcontentloaded")
            advance_focus = "Alt+Tab" if use_webkit else "Tab"

            def tab_to(target, count=36):
                for _ in range(count):
                    if target.evaluate("node => document.activeElement === node"):
                        return
                    page.keyboard.press(advance_focus)
                expect(target).to_be_focused()

            access_code = page.get_by_label("Listener access code", exact=True)
            tab_to(access_code)
            page.keyboard.type(self.token)
            page.keyboard.press(advance_focus)
            expect(page.get_by_role("button", name="Connect", exact=True)).to_be_focused()
            page.keyboard.press("Enter")
            expect(page.locator("#passphrase")).to_be_focused()
            expect(access_code).to_have_value("")
            page.keyboard.type("incorrect synthetic passphrase")
            with operation_response(page, "vault-unlock") as rejected:
                page.keyboard.press("Enter")
            self.assertEqual(rejected.value.status, 400)
            expect(page.locator("#announcement")).not_to_be_empty()
            self.assertIn("status", page.locator("#announcement").aria_snapshot())
            expect(page.locator("#passphrase")).to_be_focused()
            page.keyboard.type(credentials["passphrase"])
            with operation_response(page, "workstation-overview") as overview:
                with operation_response(page, "vault-unlock") as unlocked:
                    page.keyboard.press("Enter")
                self.assertEqual(unlocked.value.status, 200)
            self.assertEqual(overview.value.status, 200)
            heading = page.locator("#view-title")
            expect(heading).to_be_focused()
            expect(heading).to_have_text("Command Center")
            self.assertTrue(page.evaluate("""() => {
              const focused = document.activeElement.getBoundingClientRect();
              const toolbar = document.querySelector(".topbar").getBoundingClientRect();
              return focused.bottom > toolbar.bottom && focused.top < innerHeight &&
                document.documentElement.scrollWidth <= innerWidth;
            }"""))

            toggle = page.get_by_role("button", name="Modules", exact=True)
            tab_to(toggle)
            page.keyboard.press("Space")
            expect(toggle).to_have_attribute("aria-expanded", "true")
            page.keyboard.press(advance_focus)
            expect(page.get_by_role("button", name="Command Center", exact=True)).to_be_focused()
            page.keyboard.press("Escape")
            expect(toggle).to_be_focused()
            expect(toggle).to_have_attribute("aria-expanded", "false")

            search = page.get_by_role("searchbox", name="Search this compartment")
            tab_to(search)
            page.keyboard.type("Missing observation")
            page.keyboard.press("Enter")
            summary = page.locator("#search-summary")
            expect(summary).to_have_text("No records matched your search.")
            self.assertIn("status: No records matched your search.", summary.aria_snapshot())
            expect(search).to_be_focused()
            page.keyboard.press("ControlOrMeta+a")
            page.keyboard.type("Unique reference reading")
            page.keyboard.press("Enter")
            expect(summary).to_have_text("Showing records 1 to 1 of 1.")
            expect(search).to_be_focused()
            record = page.get_by_role("button", name="Calibration record", exact=True)
            tab_to(record)
            page.keyboard.press("Enter")
            expect(page.get_by_role("heading", name="Calibration record", exact=True)).to_be_focused()
            text_region = page.get_by_role("region", name="Extracted document text")
            tab_to(text_region)
            page.keyboard.press("PageDown")
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and text_region.evaluate("node => node.scrollTop") == 0:
                time.sleep(0.05)
            self.assertGreater(text_region.evaluate("node => node.scrollTop"), 0)

            import_text = page.get_by_role("button", name="Import text", exact=True)
            tab_to(import_text)
            page.keyboard.press("Space")
            dialog = page.get_by_role("dialog", name="Import text", exact=True)
            expect(dialog).to_be_visible()
            expect(dialog.get_by_label("Title", exact=True)).to_be_focused()
            self.assertTrue(dialog.evaluate("node => node.matches(':modal')"))
            if not use_webkit:
                protocol = page.context.new_cdp_session(page)
                nodes = protocol.send("Accessibility.getFullAXTree")["nodes"]
                modal = next(node for node in nodes if not node["ignored"]
                             and node.get("role", {}).get("value") == "dialog"
                             and node.get("name", {}).get("value") == "Import text")
                self.assertTrue(any(field["name"] == "modal" and field["value"]["value"]
                                    for field in modal["properties"]))
                protocol.detach()
            page.keyboard.type("Synthetic rejected document")

            def reject_import(route):
                if route.request.post_data_json.get("operation") != "import-text":
                    route.continue_()
                    return
                route.fulfill(status=400, json={"ok": False, "code": "invalid_request",
                                              "error": "Synthetic edit could not be saved."})

            page.route("**/api/v1/operations", reject_import)
            tab_to(dialog.get_by_role("button", name="Save", exact=True))
            page.keyboard.press("Enter")
            feedback = dialog.get_by_role("status")
            expect(feedback).to_have_text("Synthetic edit could not be saved.")
            self.assertIn("status: Synthetic edit could not be saved.", feedback.aria_snapshot())
            page.unroute("**/api/v1/operations", reject_import)
            page.keyboard.press("Escape")
            expect(dialog).to_be_hidden()
            expect(import_text).to_be_focused()

            tab_to(toggle)
            page.keyboard.press("Enter")
            tab_to(page.get_by_role("button", name="Analyst", exact=True))
            page.keyboard.press("Enter")
            expect(heading).to_have_text("Analyst")
            expect(heading).to_be_focused()
            lookup = page.get_by_role("searchbox", name="Source query")
            tab_to(lookup)
            page.keyboard.type("Unique reference reading")
            page.keyboard.press("Enter")
            expect(summary).to_have_text("One source excerpt found.")
            expect(lookup).to_be_focused()

            tab_to(page.get_by_role("button", name="Lock", exact=True))
            page.keyboard.press("Space")
            expect(page.locator("#passphrase")).to_be_focused()
            expect(summary).to_be_empty()
            tree = page.locator("body").aria_snapshot()
            self.assertNotIn("Calibration record", tree)
            self.assertNotIn("Keyboard fixture compartment", tree)
            if use_webkit:
                print(f"Playwright WebKit {browser.version}")
            browser.close()

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1" and os.environ.get("CITADEL_AXE_SOURCE"),
                         "set CITADEL_BROWSER_TEST=1 and point CITADEL_AXE_SOURCE to axe.min.js")
    def test_browser_axe_task_states(self):
        from playwright.sync_api import expect, sync_playwright

        self.managed_recovery_roots()
        password = "synthetic axe fixture passphrase"
        bearer = {"Authorization": "Bearer " + self.token}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, "passphrase": password, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        vault = call("vault-create", name="Accessibility scan fixture")["vault"]
        compartment = call("compartment-create", vault=vault, name="Synthetic task scope", classification=1)["id"]
        call("import-text", vault=vault, compartment=compartment, title="Synthetic evidence",
             source="Fictional reading from a test instrument")
        source = Path(os.environ["CITADEL_AXE_SOURCE"]).read_text(encoding="utf-8")
        results = []
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=str(CHROME), headless=True)
            for label, size in (("desktop", {"width": 1280, "height": 820}),
                                ("mobile", {"width": 320, "height": 660})):
                page = browser.new_page(viewport=size, reduced_motion="reduce")
                page.goto(self.url, wait_until="domcontentloaded")
                page.evaluate(source)

                def scan(state):
                    result = page.evaluate("""async () => {
                      const {testEngine, passes, incomplete, violations} = await axe.run({
                        runOnly: {type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]}
                      });
                      return {
                        engine: testEngine.version,
                        passed_rules: passes.length,
                        manual_review_rules: incomplete.map(item => ({
                          rule: item.id, targets: item.nodes.map(node => node.target)
                        })),
                        violations: violations.map(item => ({rule: item.id, targets: item.nodes.map(node => node.target)}))
                      };
                    }""")
                    results.append({"viewport": label, "state": state, **result})

                scan("listener-connect")
                self.connect_workstation(page)
                unlock = page.get_by_role("button", name="Unlock vault")
                expect(unlock).to_be_enabled()
                scan("locked")
                page.locator("#passphrase").fill(password)
                unlock.click()
                expect(page.locator("#view-title")).to_be_focused()
                scan("command-center")
                page.get_by_role("button", name="Import text", exact=True).click()
                expect(page.get_by_role("dialog", name="Import text", exact=True)).to_be_visible()
                scan("import-dialog")
                page.keyboard.press("Escape")
                if label == "mobile":
                    page.get_by_role("button", name="Modules", exact=True).click()
                page.locator('nav button[data-view="documents"]').click()
                page.get_by_role("button", name="Synthetic evidence", exact=True).click()
                expect(page.get_by_role("heading", name="Synthetic evidence", exact=True)).to_be_focused()
                scan("document-examination")
                if label == "mobile":
                    page.get_by_role("button", name="Modules", exact=True).click()
                page.locator('nav button[data-view="recovery"]').click()
                expect(page.locator("#view-title")).to_have_text("Recovery")
                page.get_by_role("button", name="Review new vault backup", exact=True).click()
                expect(page.get_by_role("heading", name="Reviewed encrypted vault backup")).to_be_focused()
                scan("recovery-review")
                page.get_by_role("button", name="Create encrypted backup", exact=True).click()
                expect(page.get_by_role("heading", name="Encrypted backup completed")).to_be_focused()
                scan("recovery-backup-receipt")
                page.close()
            browser.close()
        print(json.dumps({"axe_task_states": results}, sort_keys=True))
        self.assertTrue(all(row["passed_rules"] > 0 and not row["violations"] for row in results), results)

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_command_center_navigation_preferences_and_scope_cleanup(self):
        from playwright.sync_api import expect, sync_playwright

        valid = {"Authorization": "Bearer " + self.token}
        credentials = {"passphrase": "synthetic command center passphrase"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **credentials, **fields}, **valid)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        credentials["vault"] = call("vault-create", name="Synthetic Command Vault")["vault"]
        selected = call("compartment-create", name="Research Alpha", classification=2)["id"]
        other = call("compartment-create", name="Research Beta", classification=3)["id"]
        call("import-text", compartment=selected, title="Calibrated fixture", source="Observed calibration")
        call("import-text", compartment=other, title="Unselected fixture", source="Other compartment record")

        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 820}, reduced_motion="reduce")
            page = context.new_page()
            self.open_workstation(page)
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(credentials["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            expect(page.locator("#lock-state")).to_have_text("UNLOCKED")
            page.locator("#compartment").select_option(selected)
            expect(page.locator("#context-compartment")).to_have_text("Research Alpha")
            expect(page.locator("#scope")).to_have_text("CONFIDENTIAL")
            expect(page.get_by_role("heading", name="Recent records", exact=True)).to_be_visible()
            expect(page.get_by_text("Calibrated fixture", exact=True)).to_be_visible()
            expect(page.get_by_text("Unselected fixture", exact=True)).to_have_count(0)
            expect(page.locator("nav button")).to_have_count(22)
            page.get_by_role("link", name="Skip to workspace").focus()
            page.keyboard.press("Enter")
            expect(page.locator("#view-title")).to_be_focused()
            for view in ("vaults", "compartments", "documents", "search", "analyst", "intelligence", "evidence",
                         "graph", "board", "timeline", "dossiers", "notebook", "missions", "firewall", "activity",
                         "automation", "terminal", "courier", "recovery", "diagnostics", "settings"):
                nav = page.locator(f'nav button[data-view="{view}"]')
                nav.focus()
                page.keyboard.press("Enter")
                expect(nav).to_have_attribute("aria-current", "page")
                expect(page.locator("#view-title")).to_be_focused()
                expect(page.locator("#notice")).to_be_hidden()
            page.locator('nav button[data-view="activity"]').click()
            pane = page.locator("#results").get_by_role("heading", name="Compartment activity").locator("..")
            added = pane.get_by_text("record.add", exact=True)
            expect(added).to_have_count(1)
            call("record-add", compartment=selected, kind="note", title="New selected activity")
            call("record-add", compartment=other, kind="note", title="New outside activity")
            pane.get_by_role("button", name="Check for new activity").click()
            expect(added).to_have_count(2)
            pane.get_by_role("button", name="Check for new activity").click()
            expect(pane.get_by_text("No new activity.", exact=True)).to_be_visible()
            page.locator('nav button[data-view="settings"]').click()
            page.get_by_label("Interface density").select_option("compact")
            page.get_by_label("Motion", exact=True).select_option("reduced")
            self.assertEqual(page.locator("body").get_attribute("data-density"), "compact")
            second = context.new_page()
            self.open_workstation(second)
            expect(second.locator("body")).to_have_attribute("data-density", "compact")
            expect(second.locator("body")).to_have_attribute("data-motion", "reduced")
            second.close()
            page.set_viewport_size({"width": 390, "height": 740})
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
            expect(page.locator("#workstation-nav")).to_be_hidden()
            page.get_by_role("button", name="Modules", exact=True).click()
            page.get_by_role("button", name="Command Center", exact=True).click()
            expect(page.get_by_role("heading", name="Command Center", exact=True)).to_be_visible()
            expect(page.locator("#workstation-nav")).to_be_hidden()
            page.get_by_role("button", name="Lock", exact=True).click()
            for element in ("vault-title", "context-compartment", "scope", "context-provider", "results"):
                expect(page.locator("#" + element)).to_be_empty()
            expect(page.get_by_role("link", name="Skip to workspace")).to_be_hidden()
            browser.close()

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_visualizations_and_intelligence_board(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic visual workspace passphrase"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Board fixture")["vault"]
        scope = call("compartment-create", name="Visual workspace", classification=0)["id"]
        other = call("compartment-create", name="Separate workspace", classification=1)["id"]
        source = call("import-text", compartment=scope, title="Board original", source="Original text")["id"]
        claim = call("record-add", compartment=scope, kind="claim", title="Board claim",
                     details={"support": [source]})["id"]
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            self.open_workstation(page)
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            page.locator('nav button[data-view="graph"]').click()
            dataset = page.get_by_label("Dataset", exact=True)
            expect(page.get_by_text("No records for this dataset.")).to_be_visible()
            dataset.select_option("lineage")
            expect(page.locator(".network-picture")).to_be_visible()
            expect(page.get_by_text("Board claim → Cited original → Board original")).to_be_visible()
            page.get_by_label("Zoom", exact=True).select_option("1.5")
            self.assertEqual(page.locator(".network-picture").evaluate("node => node.offsetWidth"), 1275)
            query = page.get_by_label("Filter loaded data")
            query.fill("No matching record")
            expect(page.get_by_text("No loaded data matches the filter.")).to_be_visible()
            query.fill("")
            dataset.select_option("classification")
            expect(page.locator(".visualization-output meter").first).to_be_visible()

            page.locator('nav button[data-view="documents"]').click()
            page.get_by_role("button", name="Board original", exact=True).click()
            page.get_by_role("button", name="Import text version").click()
            editor = page.locator("#editor")
            editor.get_by_label("Title").fill("Edited original")
            editor.get_by_label("Text", exact=True).fill("Updated document body")
            editor.get_by_role("button", name="Save", exact=True).click()
            expect(page.get_by_role("button", name="Edited original", exact=True)).to_be_visible()
            page.locator('nav button[data-view="graph"]').click()
            expect(page.get_by_text("No records for this dataset.")).to_be_visible()
            dataset.select_option("versions")
            page.get_by_role("button", name="Compare Edited original", exact=True).click()
            comparison = page.locator(".revision-comparison")
            expect(comparison.get_by_text("Original text", exact=True)).to_be_visible()
            expect(comparison.get_by_text("Updated document body", exact=True)).to_be_visible()

            page.locator('nav button[data-view="board"]').click()
            page.get_by_label("Board name").fill("Review board")
            page.get_by_label("Card type").select_option("claim")
            page.get_by_label("Source record", exact=True).select_option(claim)
            page.get_by_label("Card label").fill("Claim card")
            page.get_by_role("button", name="Add card").click()
            page.get_by_label("Card type").select_option("evidence")
            page.get_by_label("Source record", exact=True).select_option(source)
            page.get_by_label("Card label").fill("Evidence card")
            page.get_by_role("button", name="Add card").click()
            handle = page.get_by_role("button", name="Move Claim card", exact=True)
            handle.focus()
            page.keyboard.press("Shift+ArrowRight")
            expect(handle).to_have_attribute("title", "Position 7, 4")
            page.get_by_label("From card").select_option(label="Claim card")
            page.get_by_label("To card").select_option(label="Evidence card")
            page.get_by_label("Connection label").fill("Compare")
            page.get_by_role("button", name="Connect cards").click()
            page.get_by_role("button", name="Save board").click()
            expect(page.get_by_text("Evidence citation", exact=True)).to_be_visible()
            expect(page.get_by_text("Manual", exact=True)).to_be_visible()
            page.get_by_role("button", name="Verify cited original").click()
            expect(page.get_by_text("Original verified", exact=True)).to_be_visible()
            page.locator("#compartment").select_option(other)
            selector = page.get_by_label("Saved boards")
            expect(selector.locator("option")).to_have_count(1)
            page.locator("#compartment").select_option(scope)
            selector.select_option(label="Review board")
            expect(handle).to_have_attribute("title", "Position 7, 4")
            expect(page.get_by_text("Evidence citation", exact=True)).to_be_visible()
            page.set_viewport_size({"width": 390, "height": 844})
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
            page.get_by_role("button", name="Lock", exact=True).click()
            expect(page.locator("#results")).to_be_empty()
            browser.close()

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_create_review_revision_and_schedule_report(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic browser report passphrase"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Research archive")["vault"]
        scope = call("compartment-create", name="Report browser scope", classification=1)["id"]
        call("import-text", compartment=scope, title="Reference calibration", source="A measured original.")
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            self.open_workstation(page)
            expect(page.locator("#access")).not_to_have_attribute("inert", "")
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            page.locator('nav button[data-view="dossiers"]').click()
            expect(page.get_by_label("Report template").locator("option")).to_have_count(12)
            page.get_by_label("Report title", exact=True).fill("Current intelligence report")
            page.get_by_role("button", name="Create report", exact=True).click()
            report = page.locator(".record-view")
            expect(report.get_by_text("Review status · Draft", exact=True)).to_be_visible()
            expect(report.get_by_role("heading", name="Executive summary")).to_be_visible()
            expect(report.get_by_role("button", name="Reference calibration", exact=True)).to_be_visible()
            report.get_by_role("button", name="Record review decision").click()
            expect(report.get_by_text("Review status · In review", exact=True)).to_be_visible()
            report.get_by_label("Review decision").select_option("approved")
            report.get_by_label("Review note").fill("Sources checked.")
            report.get_by_role("button", name="Record review decision").click()
            expect(report.get_by_text("Review status · Approved", exact=True)).to_be_visible()
            report.get_by_label("Revision title").fill("Follow-up report")
            report.get_by_role("button", name="Create draft revision").click()
            expect(report.get_by_role("heading", name="Follow-up report", exact=True)).to_be_visible()
            expect(report.get_by_text("Review status · Draft", exact=True)).to_be_visible()
            report.get_by_role("button", name="Open previous version").click()
            expect(report.get_by_text("Review status · Approved", exact=True)).to_be_visible()
            page.get_by_label("Report template").select_option("weekly")
            page.get_by_label("Report title", exact=True).fill("Weekly browser schedule")
            page.get_by_label("Repeat interval").select_option(label="Weekly")
            page.get_by_role("button", name="Authorize schedule").click()
            expect(page.locator("#announcement")).to_have_text("Report schedule authorized.")
            page.locator('nav button[data-view="automation"]').click()
            expect(page.get_by_text("Weekly browser schedule", exact=True)).to_be_visible()
            page.set_viewport_size({"width": 390, "height": 844})
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
            page.get_by_role("button", name="Lock", exact=True).click()
            expect(page.locator("#results")).to_be_empty()
            browser.close()
        print("Chromium report creation, review, revision, and schedule verified")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1" and os.environ.get("CITADEL_OCR_TEST") == "1",
                         "requires Chromium and the optional OCR worker")
    def test_browser_opt_in_ocr_of_selected_image(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic OCR browser passphrase"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Scanned document archive")["vault"]
        scope = call("compartment-create", name="Synthetic scans", classification=1)["id"]
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            with page.expect_response(lambda response: response.url.endswith("/api/v1/operations") and
                                      response.request.post_data_json.get("operation") == "vault-unlock") as unlocked:
                page.get_by_role("button", name="Unlock vault").click()
            envelope = unlocked.value.json()
            self.assertTrue(envelope["ok"], envelope.get("error"))
            page.locator("#compartment").select_option(scope)
            page.locator("#add-file").click()
            page.locator("#document-file").set_input_files(REPO / "fixtures/ocr/calibration.png")
            option = page.get_by_role("checkbox", name="Recognize text locally (English)")
            expect(option).to_be_visible()
            expect(option).not_to_be_checked()
            expect(page.locator("#title")).to_have_value("calibration.png")
            option.check()
            with page.expect_response(lambda response: response.url.endswith("/api/v1/operations") and
                                      response.request.post_data_json.get("operation") == "import-selected-file") as imported:
                page.locator("#editor").get_by_role("button", name="Save", exact=True).click()
            envelope = imported.value.json()
            self.assertTrue(envelope["ok"], envelope.get("error"))
            self.assertEqual(envelope["result"]["details"]["processing"]["ocr"], "extracted")
            page.get_by_role("button", name="calibration.png", exact=True).click()
            inspector = page.locator(".record-view")
            expect(inspector.locator(".document-text")).to_contain_text("MERIDIAN CALIBRATION 42")
            inspector.get_by_role("button", name="Processing", exact=True).click()
            expect(inspector.get_by_text("Image · OCR", exact=True)).to_be_visible()
            browser.close()
        print("Workstation OCR opt-in and provenance verified")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_reviews_and_saves_a_redacted_excerpt(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic redaction browser passphrase"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Redaction archive")["vault"]
        scope = call("compartment-create", name="Synthetic documents", classification=1)["id"]
        call("import-text", compartment=scope, title="Original worksheet", source="🧪 internal PRIVATE-NAME repeats PRIVATE-NAME.")

        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            page.locator('nav button[data-view="documents"]').click()
            page.get_by_role("button", name="Original worksheet", exact=True).click()
            inspector = page.locator(".record-view")
            inspector.get_by_role("button", name="Redaction", exact=True).click()
            original = inspector.get_by_role("region", name="Source text for redaction")
            original.evaluate("""element => {
                const index = element.textContent.indexOf('PRIVATE-NAME');
                const range = document.createRange();
                range.setStart(element.firstChild, index);
                range.setEnd(element.firstChild, index + 'PRIVATE-NAME'.length);
                window.getSelection().removeAllRanges();
                window.getSelection().addRange(range);
            }""")
            inspector.get_by_role("button", name="Redact selected text").click()
            inspector.get_by_role("button", name="Preview redacted text").click()
            preview = inspector.get_by_role("region", name="Verified redaction preview")
            expect(preview).to_have_text("🧪 internal [REDACTED] repeats [REDACTED].")
            expect(original).to_contain_text("PRIVATE-NAME")
            inspector.get_by_role("button", name="Confirm and save redacted copy").click()
            expect(inspector.get_by_role("heading", name="Redacted document", exact=True)).to_be_visible()
            inspector.get_by_role("button", name="Verify redacted copy").click()
            expect(inspector.get_by_text("Redacted copy and source verified.", exact=True)).to_be_visible()
            page.get_by_role("button", name="Original worksheet", exact=True).click()
            inspector.get_by_role("button", name="Redaction", exact=True).click()
            inspector.get_by_role("button", name="Show redaction history").click()
            expect(inspector.get_by_role("button", name="Redacted document", exact=True)).to_be_visible()
            browser.close()
        print("Chromium verified redaction preview, confirmation and history")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_reviews_pdf_regions_and_verifies_saved_copy(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic PDF redaction browser passphrase"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="PDF redaction archive")["vault"]
        scope = call("compartment-create", name="Synthetic PDF documents", classification=1)["id"]
        payload = jpeg_scan_pdf()
        call("import-selected-file", compartment=scope, title="PDF review sheet", filename="review.pdf",
             source=base64.b64encode(payload).decode("ascii"))
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            page.locator('nav button[data-view="documents"]').click()
            page.get_by_role("button", name="PDF review sheet", exact=True).click()
            inspector = page.locator(".record-view")
            inspector.get_by_role("button", name="PDF regions", exact=True).click()
            inspector.get_by_role("button", name="Show source page", exact=True).click()
            source = inspector.get_by_role("img", name="PDF page 1", exact=True)
            expect(source).to_be_visible()
            self.assertTrue(source.evaluate("""canvas => canvas.getContext('2d')
                .getImageData(0, 0, canvas.width, canvas.height).data
                .some((value, index) => index % 4 !== 3 && value < 128)"""))
            source.scroll_into_view_if_needed()
            rect = source.bounding_box()
            page.mouse.move(rect["x"] + rect["width"] * .1, rect["y"] + rect["height"] * .1)
            page.mouse.down()
            page.mouse.move(rect["x"] + rect["width"] * .6, rect["y"] + rect["height"] * .6)
            page.mouse.up()
            inspector.get_by_role("button", name="Add region", exact=True).click()
            expect(inspector.get_by_role("button", name="Remove region 1", exact=True)).to_be_visible()
            inspector.get_by_role("button", name="Preview redacted PDF", exact=True).click()
            result = inspector.get_by_role("img", name="Redacted PDF page 1", exact=True)
            expect(result).to_be_visible()
            colors = result.evaluate("""canvas => {
                const pixels = canvas.getContext('2d');
                return [0.3, 0.85].map(x => Array.from(pixels.getImageData(canvas.width * x, canvas.height * .3, 1, 1).data));
            }""")
            self.assertEqual(colors, [[0, 0, 0, 255], [255, 255, 255, 255]])
            inspector.get_by_role("button", name="Confirm and save redacted PDF", exact=True).click()
            expect(inspector.get_by_role("heading", name="Redacted PDF", exact=True)).to_be_visible()
            inspector.get_by_role("button", name="Verify redacted copy", exact=True).click()
            expect(inspector.get_by_text("Redacted copy and source verified.", exact=True)).to_be_visible()
            browser.close()
        print("Chromium verified PDF region selection and masked artifact review")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_imports_multiple_files_and_a_folder(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic batch browser passphrase"}

        def call(operation, expected=200, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, expected, body)
            return json.loads(body).get("result")

        access["vault"] = call("vault-create", name="Batch browser archive")["vault"]
        scope = call("compartment-create", name="Selected sources", classification=1)["id"]
        call("import-directory", expected=403, compartment=scope, source="/tmp")
        call("import-selected-files", expected=400, compartment=scope, files=[
            {"filename": "bad.txt", "relative_path": "../bad.txt", "source": "YQ=="}])
        call("import-selected-files", expected=400, compartment=scope, files=[
            {"filename": "valid-first.txt", "source": "YQ=="}, {"filename": "malformed-second.txt", "source": "!"}])
        self.assertEqual(call("records", compartment=scope)["total"], 0)
        folder_root = tempfile.TemporaryDirectory(prefix="citadel-browser-source-")
        self.addCleanup(folder_root.cleanup)
        folder = Path(folder_root.name) / "Fictional folder"
        (folder / "nested").mkdir(parents=True)
        (folder / "folder-root.txt").write_text("Folder root content")
        (folder / "nested" / "folder-child.txt").write_text("Folder child content")

        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            add = page.get_by_role("button", name="Import file", exact=True)
            save = page.locator("#editor").get_by_role("button", name="Save", exact=True)
            add.click()
            page.locator("#document-file").set_input_files([
                {"name": "picked-one.txt", "mimeType": "text/plain", "buffer": b"First selected document"},
                {"name": "picked-two.txt", "mimeType": "text/plain", "buffer": b"Second selected document"}])
            save.click()
            expect(page.get_by_text("Imported 2 documents.", exact=True).first).to_be_visible()
            add.click()
            page.locator("#document-directory").set_input_files(folder)
            save.click()
            expect(page.get_by_role("button", name="folder-child.txt", exact=True)).to_be_visible()
            add.click()
            page.locator("#editor-file").evaluate("""target => {
                const files = new DataTransfer();
                files.items.add(new File(['First dropped document'], 'dropped-one.txt'));
                files.items.add(new File(['Second dropped document'], 'dropped-two.txt'));
                target.dispatchEvent(new DragEvent('drop', {bubbles: true, cancelable: true, dataTransfer: files}));
            }""")
            save.click()
            for name in ("picked-one.txt", "picked-two.txt", "folder-root.txt", "folder-child.txt",
                         "dropped-one.txt", "dropped-two.txt"):
                expect(page.get_by_role("button", name=name, exact=True)).to_be_visible()
            page.get_by_role("button", name="folder-child.txt", exact=True).click()
            inspector = page.locator(".record-view")
            inspector.get_by_role("button", name="Metadata", exact=True).click()
            expect(inspector.get_by_text("Fictional folder/nested/folder-child.txt", exact=True)).to_be_visible()
            browser.close()
        print("Chromium verified multiple files, folder selection, and batch drag and drop")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_explicitly_imports_zip_members(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "fictional workstation archive password"}

        def call(operation, expected=200, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, expected, body)
            return json.loads(body).get("result")

        access["vault"] = call("vault-create", name="ZIP workstation fixture")["vault"]
        scope = call("compartment-create", name="Selected ZIPs", classification=1)["id"]
        call("import-archive", expected=403, compartment=scope, source="/tmp/archive.zip")
        invalid = base64.b64encode(zip_bundle([("../blocked.txt", "invalid")])).decode()
        call("import-selected-archive", expected=400, compartment=scope, filename="invalid.zip", source=invalid)
        self.assertEqual(call("records", compartment=scope)["total"], 0)

        fixture = zip_bundle([("survey/calibration.txt", "Fictional survey calibration")])
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page()
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            add = page.get_by_role("button", name="Import file", exact=True)
            save = page.locator("#editor").get_by_role("button", name="Save", exact=True)
            selected = page.get_by_role("checkbox", name="Import ZIP members as documents")
            add.click()
            page.locator("#document-file").set_input_files({
                "name": "survey.zip", "mimeType": "application/zip", "buffer": fixture})
            expect(selected).not_to_be_checked()
            save.click()
            expect(page.get_by_role("button", name="survey.zip", exact=True)).to_be_visible()
            self.assertEqual(call("records", compartment=scope)["total"], 1)
            add.click()
            page.locator("#document-file").set_input_files({
                "name": "survey.zip", "mimeType": "application/zip", "buffer": fixture})
            selected.check()
            save.click()
            expect(page.get_by_text("Imported 2 documents.", exact=True).first).to_be_visible()
            page.get_by_role("button", name="calibration.txt", exact=True).click()
            inspector = page.locator(".record-view")
            inspector.get_by_role("button", name="Metadata", exact=True).click()
            expect(inspector.get_by_text("survey/calibration.txt", exact=True)).to_be_visible()
            expect(inspector.get_by_text("Source archive", exact=True)).to_be_visible()
            browser.close()
        print("Chromium verified explicit ZIP member import and archive provenance")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_examines_email_as_inert_scoped_evidence(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "fictional email workspace password"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Mail workstation fixture")["vault"]
        scope = call("compartment-create", name="Survey messages", classification=1)["id"]
        url = "http://127.0.0.1:49823/mail-tracking-pixel"
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page()
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            page.get_by_role("button", name="Import file", exact=True).click()
            page.locator("#document-file").set_input_files({
                "name": "survey.eml", "mimeType": "message/rfc822", "buffer": mail_fixture(url)})
            page.locator("#editor").get_by_role("button", name="Save", exact=True).click()
            page.get_by_role("button", name="survey.eml", exact=True).click()
            inspector = page.locator(".record-view")
            expect(inspector.get_by_text("Café calibration reading 42.", exact=False).first).to_be_visible(timeout=15000)
            expect(inspector.get_by_text("HTML-only beacon", exact=False)).to_have_count(0)
            expect(inspector.get_by_text("Private attachment payload", exact=False)).to_have_count(0)
            expect(inspector.locator('img[src*="mail-tracking-pixel"]')).to_have_count(0)
            self.assertNotIn(url, requests)
            hit = call("search", compartment=scope, query="calibration reading 42")["hits"][0]
            self.assertEqual(hit["source"]["part"], "Message 01 text 01")
            self.assertTrue(call("evidence-verify", compartment=scope, id=hit["id"])["verified"])
            browser.close()
        print("Chromium verified inert email examination and message-part provenance")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_examines_media_metadata_as_scoped_evidence(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "fictional media workspace password"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Media workstation fixture")["vault"]
        scope = call("compartment-create", name="Survey recordings", classification=1)["id"]
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page()
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            page.get_by_role("button", name="Import file", exact=True).click()
            page.locator("#document-file").set_input_files([
                {"name": "field.wav", "mimeType": "audio/wav", "buffer": wave_fixture(b"\0" * (8000 * 2 * 4))},
                {"name": "survey.mp4", "mimeType": "video/mp4", "buffer": movie_fixture()},
            ])
            page.locator("#editor").get_by_role("button", name="Save", exact=True).click()
            inspector = page.locator(".record-view")
            page.get_by_role("button", name="field.wav", exact=True).click()
            expect(inspector.get_by_text("Sample rate: 8000 Hz", exact=False).first).to_be_visible(timeout=15000)
            expect(inspector.locator("audio")).to_have_count(0)
            page.evaluate("""() => {
                const revoke = URL.revokeObjectURL.bind(URL);
                window.revokedAudioUrls = [];
                URL.revokeObjectURL = url => { window.revokedAudioUrls.push(url); revoke(url); };
            }""")
            inspector.get_by_role("button", name="Load audio preview").click()
            player = inspector.locator("audio")
            expect(player).to_be_visible()
            expect(inspector.get_by_role("status")).to_have_text("0.00–3.00 s of 4.00 s")
            duration = player.evaluate("""async node => {
                if (!node.readyState) {
                    await new Promise(resolve => node.addEventListener("loadedmetadata", resolve, {once: true}));
                }
                return node.duration;
            }""")
            self.assertEqual(duration, 3)
            self.assertTrue(player.evaluate("node => node.paused"))
            first_url = player.get_attribute("src")
            self.assertTrue(first_url.startswith(f"blob:http://{self.authority}/"))
            position = player.evaluate("""async node => {
                node.muted = true;
                await node.play();
                if (!node.currentTime) {
                    await new Promise(resolve => node.addEventListener("timeupdate", resolve, {once: true}));
                }
                return node.currentTime;
            }""")
            self.assertGreater(position, 0)
            inspector.get_by_role("button", name="Next excerpt").click()
            expect(inspector.get_by_role("status")).to_have_text("3.00–4.00 s of 4.00 s")
            expect(inspector.get_by_role("button", name="Next excerpt")).to_be_disabled()
            self.assertIn(first_url, page.evaluate("window.revokedAudioUrls"))
            last_url = player.get_attribute("src")
            page.get_by_role("button", name="survey.mp4", exact=True).click()
            expect(inspector.get_by_text("Display width: 320 px", exact=False).first).to_be_visible(timeout=15000)
            expect(inspector.locator("audio, video")).to_have_count(0)
            self.assertIn(last_url, page.evaluate("window.revokedAudioUrls"))
            hit = call("search", compartment=scope, query="Display width: 320")["hits"][0]
            self.assertEqual(hit["source"]["part"], "Track 01 metadata")
            self.assertTrue(call("evidence-verify", compartment=scope, id=hit["id"])["verified"])
            page.get_by_role("button", name="field.wav", exact=True).click()
            inspector.get_by_role("button", name="Load audio preview").click()
            expect(player).to_be_visible()
            locked_url = player.get_attribute("src")
            page.locator("#lock").click()
            expect(page.locator("audio")).to_have_count(0)
            self.assertIn(locked_url, page.evaluate("window.revokedAudioUrls"))
            browser.close()
        print("Chromium verified inert media metadata and track provenance")
        print("Chromium played scoped WAV excerpts and released playback on navigation and lock")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_plays_verified_mp4_and_m4a_in_memory(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic movie playback passphrase"}

        def call(operation, **fields):
            status, _, response = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, response)
            return json.loads(response)["result"]

        access["vault"] = call("vault-create", name="Synthetic media review")["vault"]
        scope = call("compartment-create", name="Movie evidence", classification=1)["id"]
        for extension in ("mp4", "m4a"):
            sample = (REPO / f"fixtures/media/synthetic.{extension}").read_bytes()
            if extension == "mp4":
                path = Path(self.tmp.name) / "two-blocks.mp4"
                path.write_bytes(sample + struct.pack(">I4s", 262152, b"free") + bytes(262144))
                self.import_movie_file(access, scope, path, "Synthetic video")
            else:
                call("import-selected-file", compartment=scope, title="Synthetic AAC", filename="survey.m4a",
                     source=base64.b64encode(sample).decode())
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page()
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            page.locator('nav button[data-view="documents"]').click()
            page.evaluate("""() => {
                const revoke = URL.revokeObjectURL.bind(URL);
                window.revokedMediaUrls = [];
                URL.revokeObjectURL = url => { window.revokedMediaUrls.push(url); revoke(url); };
            }""")
            inspector = page.locator(".record-view")
            for title, tag in [("Synthetic video", "video"), ("Synthetic AAC", "audio")]:
                page.get_by_role("button", name=title, exact=True).click()
                expect(inspector.locator(tag)).to_have_count(0)
                inspector.get_by_role("button", name="Load media preview").click()
                player = inspector.locator(tag)
                expect(player).to_be_visible()
                url = player.get_attribute("src")
                self.assertTrue(url.startswith(f"blob:http://{self.authority}/"))
                position = player.evaluate("""async node => {
                    node.muted = true;
                    await node.play();
                    if (!node.currentTime) {
                        await new Promise(resolve => node.addEventListener("timeupdate", resolve, {once: true}));
                    }
                    return [node.currentTime, node.videoWidth, node.videoHeight];
                }""")
                self.assertGreater(position[0], 0)
                if tag == "video":
                    self.assertEqual(position[1:], [96, 64])
                inspector.get_by_role("button", name="Metadata", exact=True).click()
                expect(inspector.locator(tag)).to_have_count(0)
                self.assertIn(url, page.evaluate("window.revokedMediaUrls"))
            self.assertTrue(all(url.startswith((f"http://{self.authority}/", f"blob:http://{self.authority}/"))
                                for url in requests))
            browser.close()
        print("Chromium played verified MP4 and M4A from local memory and released both players")

    def import_movie_file(self, access, scope, path, title):
        process = subprocess.run([REPO / "citadel", "request"], input=json.dumps({
            "operation": "import-file", **access, "compartment": scope, "title": title, "source": str(path),
        }) + "\n", capture_output=True, text=True, timeout=30, check=True,
            env={**os.environ, "CITADEL_HOME": self.tmp.name})
        self.assertTrue(json.loads(process.stdout)["ok"])

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_examines_saved_html_and_mhtml_as_inert_evidence(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "fictional saved pages password"}

        def call(operation, **fields):
            deadline = time.monotonic() + 5
            while True:
                status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
                if status != 429 or json.loads(body).get("code") != "busy" or time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Saved pages workspace")["vault"]
        scope = call("compartment-create", name="Survey captures", classification=1)["id"]
        url = "http://127.0.0.1:49824/remote-web-import-resource"
        html = saved_page_fixture(url)
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page()
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            page.get_by_role("button", name="Import file", exact=True).click()
            page.locator("#document-file").set_input_files([
                {"name": "survey.html", "mimeType": "text/html", "buffer": html},
                {"name": "survey.mht", "mimeType": "multipart/related", "buffer": saved_page_archive(html)},
            ])
            page.locator("#editor").get_by_role("button", name="Save", exact=True).click()
            inspector = page.locator(".record-view")
            for name in ("survey.html", "survey.mht"):
                page.get_by_role("button", name=name, exact=True).click()
                expect(inspector.get_by_role("heading", name=name, exact=True)).to_be_visible(timeout=15000)
                expect(inspector.get_by_text("Intake retained tide gauge 42", exact=False).first).to_be_visible(timeout=15000)
                expect(inspector.get_by_text("active script marker", exact=False)).to_have_count(0)
                expect(inspector.locator('iframe, script, img[src*="remote-web-import-resource"]')).to_have_count(0)
            self.assertNotIn(url, requests)
            hits = call("search", compartment=scope, query="tide gauge 42", document_type="mht")["hits"]
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["source"]["part"], "Page section 01")
            self.assertTrue(call("evidence-verify", compartment=scope, id=hits[0]["id"])["verified"])
            browser.close()
        print("Chromium verified inert saved web page examination and section provenance")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_examines_structured_json_csv_as_inert_evidence(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "fictional structured documents password"}

        def call(operation, **fields):
            deadline = time.monotonic() + 5
            while True:
                status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
                if status != 429 or json.loads(body).get("code") != "busy" or time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Dataset workstation fixture")["vault"]
        scope = call("compartment-create", name="Survey datasets", classification=1)["id"]
        url = "http://127.0.0.1:49825/dataset-canary"
        document, table = structured_fixtures(url)
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page()
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            page.get_by_role("button", name="Import file", exact=True).click()
            page.locator("#document-file").set_input_files([
                {"name": "survey.json", "mimeType": "application/json", "buffer": document.encode()},
                {"name": "survey.csv", "mimeType": "text/csv", "buffer": table.encode()},
            ])
            page.locator("#editor").get_by_role("button", name="Save", exact=True).click()
            inspector = page.locator(".record-view")
            page.get_by_role("button", name="survey.json", exact=True).click()
            expect(inspector.get_by_text("🧭 Café", exact=False).first).to_be_visible(timeout=15000)
            page.get_by_role("button", name="survey.csv", exact=True).click()
            expect(inspector.get_by_text("Multiline shoreline observation", exact=False).first).to_be_visible(timeout=15000)
            expect(inspector.locator('img[src*="dataset-canary"]')).to_have_count(0)
            self.assertNotIn(url, requests)
            hits = call("search", compartment=scope, query="Multiline shoreline observation", document_type="csv")["hits"]
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["source"]["part"], "CSV record 0002")
            self.assertTrue(call("evidence-verify", compartment=scope, id=hits[0]["id"])["verified"])
            browser.close()
        print("Chromium verified inert structured data and record provenance")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_examines_xml_and_yaml_as_inert_evidence(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "fictional markup datasets password"}

        def call(operation, **fields):
            deadline = time.monotonic() + 5
            while True:
                status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
                if status != 429 or json.loads(body).get("code") != "busy" or time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Markup workstation fixture")["vault"]
        scope = call("compartment-create", name="Survey files", classification=1)["id"]
        url = "http://127.0.0.1:49826/markup-canary"
        xml, yaml = markup_datasets(url)
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page()
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            page.get_by_role("button", name="Import file", exact=True).click()
            page.locator("#document-file").set_input_files([
                {"name": "survey.xml", "mimeType": "application/xml", "buffer": xml.encode()},
                {"name": "survey.yaml", "mimeType": "application/yaml", "buffer": yaml.encode()},
            ])
            page.locator("#editor").get_by_role("button", name="Save", exact=True).click()
            inspector = page.locator(".record-view")
            for name, text in (("survey.xml", "Meridian &amp; café"), ("survey.yaml", "Harbor gauge 42")):
                page.get_by_role("button", name=name, exact=True).click()
                expect(inspector.get_by_role("heading", name=name, exact=True)).to_be_visible(timeout=15000)
                expect(inspector.get_by_text(text, exact=False).first).to_be_visible(timeout=15000)
                expect(inspector.locator('img[src*="markup-canary"]')).to_have_count(0)
            self.assertNotIn(url, requests)
            for extension, part in (("xml", "XML element 0002"), ("yaml", "YAML section 0002")):
                hits = call("search", compartment=scope, query="Harbor gauge 42", document_type=extension)["hits"]
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0]["source"]["part"], part)
                self.assertTrue(call("evidence-verify", compartment=scope, id=hits[0]["id"])["verified"])
            browser.close()
        print("Chromium verified inert XML and YAML with source provenance")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_opens_markdown_and_code_search_citations(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "fictional source citations password"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Source citation fixture")["vault"]
        scope = call("compartment-create", name="Source artifacts", classification=1)["id"]
        url = "http://127.0.0.1:49827/source-citation-canary"
        markdown, code = source_citation_fixtures(url)
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page()
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            self.open_workstation(page)
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            page.get_by_role("button", name="Unlock vault").click()
            page.locator("#compartment").select_option(scope)
            page.get_by_role("button", name="Import file", exact=True).click()
            page.locator("#document-file").set_input_files([
                {"name": "survey.md", "mimeType": "text/markdown", "buffer": markdown.encode()},
                {"name": "survey.py", "mimeType": "text/plain", "buffer": code.encode()},
            ])
            page.locator("#editor").get_by_role("button", name="Save", exact=True).click()
            expect(page.get_by_role("button", name="survey.md", exact=True)).to_be_visible(timeout=15000)
            page.locator("#search-mode").select_option("exact")
            for query, label, filename, section in (
                ("Second survey needle", "Markdown section 0003", "survey.md", "Markdown section 0003"),
                ("exact source needle", "Line 39", "survey.py", "Source lines 000033-000064"),
            ):
                page.locator("#query").fill(query)
                with page.expect_response(lambda response: response.request.method == "POST" and
                                          response.request.post_data_json.get("operation") == "search") as pending:
                    page.get_by_role("button", name="Search", exact=True).click()
                response = pending.value.json()
                self.assertTrue(response["ok"], response)
                self.assertEqual(len(response["result"]["hits"]), 1)
                expect(page.get_by_text(label, exact=True).first).to_be_visible(timeout=15000)
                page.get_by_role("button", name=filename, exact=True).click()
                inspection = page.locator(".record-view")
                expect(inspection.get_by_role("heading", name=section, exact=True)).to_be_visible()
                region = inspection.get_by_role("region", name="Extracted document text")
                expect(region.locator("mark")).to_have_text(query)
                expect(inspection.locator('img[src*="source-citation-canary"], script')).to_have_count(0)
            self.assertNotIn(url, requests)
            browser.close()
        print("Chromium opened original-bound Markdown and source search citations")

    @unittest.skipUnless(sys.platform == "darwin" and os.environ.get("CITADEL_NATIVE_WEBKIT_TEST") == "1",
                         "set CITADEL_NATIVE_WEBKIT_TEST=1 on macOS")
    def test_embedded_webkit_tiff_and_gif_previews(self):
        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic embedded workstation passphrase"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Embedded image fixture")["vault"]
        access["compartment"] = call("compartment-create", name="Verified images", classification=0)["id"]
        for title, filename, original in (("TIFF pages", "pages.tif", tiff_fixture()),
                                          ("GIF frames", "frames.gif", gif_fixture())):
            call("import-selected-file", title=title, filename=filename, source=base64.b64encode(original).decode())

        runner = Path(self.tmp.name) / "embedded-webkit"
        subprocess.run(["cc", "-fobjc-arc", "-O2", "-Wall", "-Wextra", "-Werror", "-framework", "AppKit",
                        "-framework", "WebKit", REPO / "tests/embedded_webkit.m", "-o", runner], check=True, timeout=30)
        outcome = subprocess.run([runner, REPO / "tests/embedded_image_preview.js"], text=True,
                                 input=json.dumps({**access, "url": self.url, "access_code": self.token}), capture_output=True, timeout=65)
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        result = json.loads(outcome.stdout)
        self.assertIn("AppleWebKit/", result.pop("user_agent"))
        self.assertEqual(result, {"tiff_pages": 2, "gif_frames": 3,
                                 "playback": ["Frame 1 of 3", "Frame 2 of 3", "Frame 3 of 3"],
                                 "document_switch_cancels": True, "lock_cancels": True, "preview_focus": True})
        print("Embedded macOS WebKit TIFF navigation and GIF playback verified")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_document_examination_counts_and_inert_previews(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic document workstation passphrase"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Document fixture")["vault"]
        scope = call("compartment-create", name="Read documents", classification=0)["id"]
        call("import-selected-file", compartment=scope, title="TIFF pages", filename="pages.tif",
             source=base64.b64encode(tiff_fixture()).decode("ascii"))
        call("import-selected-file", compartment=scope, title="GIF frames", filename="frames.gif",
             source=base64.b64encode(gif_fixture()).decode("ascii"))
        primary = "port,reading\nAlpha,42\nEntity: Harbor Valve\nClaim: The report recorded 42.\n"
        secondary = 'port,reading\nAlpha,"45, estimated"\nClaim: The reading changed.\n'
        for name, text in [("Reference", primary), ("New reading", secondary)]:
            call("import-selected-file", compartment=scope, title=name, filename="reading.csv",
                 source=base64.b64encode(text.encode()).decode("ascii"))
        previous = call("import-text", compartment=scope, title="Plain source",
                        source='<img src="https://example.invalid/examination-pixel">')["id"]
        call("import-text", compartment=scope, title="Plain successor", source="Revised literal",
             previous_revision=previous)
        raster = call("import-selected-file", compartment=scope, title="Raster", filename="raster.jpeg",
                      source=base64.b64encode((REPO / "fixtures/raster-preview.jpg").read_bytes()).decode("ascii"))["id"]
        pdf = synthetic_pdf(["", ""], action_url="https://example.invalid/pdf-open-action",
                            drawings=(b"1 0 0 rg 0 0 200 160 re f", b"0 0 1 rg 0 0 200 160 re f"))
        call("import-selected-file", compartment=scope, title="PDF pages", filename="pages.pdf",
             source=base64.b64encode(pdf).decode("ascii"))
        for batch in (range(11), range(11, 21)):
            call("import-selected-files", compartment=scope, files=[
                {"filename": f"later-{index}.txt", "title": f"Later reading {index}",
                 "source": base64.b64encode(f"Later reading {index}.".encode()).decode("ascii")}
                for index in batch
            ])
        other_scope = call("compartment-create", name="Separate document scope", classification=2)["id"]
        call("import-text", compartment=other_scope, title="Excluded comparison source", source="Different compartment.")
        board = call("board-save", compartment=scope, action="save", expected_revision=0, name="Raster board",
                     cards=[{"id": "f" * 24, "kind": "image", "record": raster,
                             "label": "Raster evidence", "x": 5, "y": 5}], links=[])["id"]

        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            self.open_workstation(page)
            expect(page.locator("#access")).not_to_have_attribute("inert", "")
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            with page.expect_response(lambda response: response.request.method == "POST" and
                                      response.request.post_data_json.get("operation") == "vault-unlock") as unlocking:
                page.get_by_role("button", name="Unlock vault").click()
            self.assertTrue(unlocking.value.ok, unlocking.value.status)
            expect(page.locator("#workstation")).to_be_visible(timeout=30000)
            expect(page.locator("#workstation")).not_to_have_attribute("inert", "", timeout=15000)
            page.locator('nav button[data-view="documents"]').press("Enter")
            expect(page.locator("#view-title")).to_have_text("Documents")
            expect(page.locator("#workstation")).not_to_have_attribute("inert", "", timeout=15000)
            page.locator("#compartment").select_option(scope)
            expect(page.locator("#context-compartment")).to_have_text("Read documents", timeout=15000)
            page.get_by_role("button", name="Reference", exact=True).click()
            inspector = page.locator(".record-view")
            inspector.get_by_role("button", name="Metadata", exact=True).click()
            expect(inspector.get_by_text("Original SHA-256", exact=True)).to_be_visible()
            inspector.get_by_role("button", name="Processing", exact=True).click()
            expect(inspector.get_by_text("citadel-document-processor/v1")).to_be_visible()
            inspector.get_by_role("button", name="Related records", exact=True).click()
            expect(inspector.get_by_text("Harbor Valve · Line 3", exact=True)).to_be_visible()
            inspector.get_by_role("button", name="Annotations", exact=True).click()
            inspector.locator(".document-text").evaluate("""element => {
                const range = document.createRange();
                range.setStart(element.firstChild, 0);
                range.setEnd(element.firstChild, 4);
                const selection = window.getSelection();
                selection.removeAllRanges();
                selection.addRange(range);
            }""")
            inspector.get_by_role("button", name="Use selected text").click()
            inspector.get_by_label("Annotation title").fill("Check first field")
            inspector.get_by_label("Annotation text").fill("Review the field name.")
            inspector.get_by_role("button", name="Save annotation").click()
            expect(inspector.get_by_role("button", name="Check first field", exact=True)).to_be_visible()
            expect(inspector.get_by_text("port", exact=True)).to_be_visible()

            page.get_by_role("button", name="Plain source", exact=True).click()
            expect(inspector.get_by_text('<img src="https://example.invalid/examination-pixel">', exact=True)).to_be_visible()
            expect(inspector.locator("img")).to_have_count(0)
            inspector.get_by_role("button", name="Versions", exact=True).click()
            inspector.get_by_role("button", name="Compare with Plain successor").click()
            expect(inspector.get_by_text("Revised literal", exact=True)).to_be_visible()
            page.get_by_role("button", name="Raster", exact=True).click()
            inspector.get_by_role("button", name="Show image preview").click()
            image = inspector.get_by_role("img", name="Verified image preview")
            expect(image).to_be_visible()
            self.assertAlmostEqual(image.evaluate("node => node.getContext('2d').getImageData(10, 10, 1, 1).data[1]"),
                                   130, delta=5)

            page.get_by_role("button", name="TIFF pages", exact=True).click()
            expect(inspector.get_by_role("img", name="TIFF page 1")).to_have_count(0)
            inspector.get_by_role("button", name="Show TIFF preview").press("Enter")
            position = inspector.get_by_role("status")
            expect(position).to_have_text("Page 1 of 2")
            expect(position).to_be_focused()
            first_tiff = inspector.get_by_role("img", name="TIFF page 1")
            expect(first_tiff).to_be_visible()
            self.assertAlmostEqual(first_tiff.evaluate(
                "node => node.getContext('2d').getImageData(1, 1, 1, 1).data[0]"), 25, delta=8)
            page.keyboard.press("Tab")
            expect(inspector.get_by_role("button", name="Next page")).to_be_focused()
            page.keyboard.press("Enter")
            expect(position).to_have_text("Page 2 of 2")
            expect(position).to_be_focused()
            expect(inspector.get_by_role("button", name="Next page")).to_be_disabled()
            second_tiff = inspector.get_by_role("img", name="TIFF page 2")
            expect(second_tiff).to_be_visible()
            self.assertAlmostEqual(second_tiff.evaluate(
                "node => node.getContext('2d').getImageData(1, 1, 1, 1).data[0]"), 190, delta=8)
            page.keyboard.press("Shift+Tab")
            expect(inspector.get_by_role("button", name="Previous page")).to_be_focused()
            page.keyboard.press("Enter")
            expect(first_tiff).to_be_visible()

            page.get_by_role("button", name="GIF frames", exact=True).click()
            expect(inspector.get_by_role("img", name="GIF frame 1")).to_have_count(0)
            inspector.get_by_role("button", name="Show GIF preview").press("Enter")
            gif_status = inspector.get_by_role("status")
            expect(gif_status).to_have_text("Frame 1 of 3")
            expect(gif_status).to_be_focused()

            def frame_pixels(frame):
                canvas = inspector.get_by_role("img", name=f"GIF frame {frame}", exact=True)
                expect(canvas).to_be_visible()
                return canvas.evaluate("""node => [[0, 0], [7, 3], [3, 2]].map(([x, y]) =>
                    Array.from(node.getContext('2d').getImageData(x, y, 1, 1).data))""")

            red, blue, green = [255, 0, 0, 255], [0, 0, 255, 255], [0, 255, 0, 255]
            self.assertEqual(frame_pixels(1), [red, red, red])
            page.keyboard.press("Tab")
            next_frame = inspector.get_by_role("button", name="Next frame")
            expect(next_frame).to_be_focused()
            page.keyboard.press("Enter")
            expect(gif_status).to_have_text("Frame 2 of 3")
            self.assertEqual(frame_pixels(2), [red, blue, red])
            expect(next_frame).to_be_focused()
            page.keyboard.press("Enter")
            expect(gif_status).to_have_text("Frame 3 of 3")
            expect(gif_status).to_be_focused()
            self.assertEqual(frame_pixels(3), [red, red, green])
            self.assertTrue(next_frame.is_disabled())
            page.keyboard.press("Shift+Tab")
            expect(inspector.get_by_role("button", name="Previous frame")).to_be_focused()
            page.keyboard.press("Enter")
            expect(gif_status).to_have_text("Frame 2 of 3")
            self.assertEqual(frame_pixels(2), [red, blue, red])

            check_gif_playback(page, inspector, page.get_by_role("button", name="PDF pages", exact=True))
            expect(inspector.get_by_role("img", name="PDF page 1")).to_have_count(0)
            inspector.get_by_role("button", name="Show PDF preview").click()
            expect(inspector.get_by_role("status")).to_have_text("Page 1 of 2")
            expect(inspector.get_by_role("button", name="Previous page")).to_be_disabled()
            first_page = inspector.get_by_role("img", name="PDF page 1")
            self.assertEqual(first_page.evaluate("node => Array.from(node.getContext('2d').getImageData(10, 10, 1, 1).data)"),
                             [255, 0, 0, 255])
            inspector.get_by_role("button", name="Next page").click()
            expect(inspector.get_by_role("status")).to_have_text("Page 2 of 2")
            expect(inspector.get_by_role("button", name="Next page")).to_be_disabled()
            second_page = inspector.get_by_role("img", name="PDF page 2")
            self.assertEqual(second_page.evaluate("node => Array.from(node.getContext('2d').getImageData(10, 10, 1, 1).data)"),
                             [0, 0, 255, 255])
            inspector.get_by_role("button", name="Previous page").click()
            expect(first_page).to_be_visible()

            page.locator('nav button[data-view="overview"]').click()
            page.get_by_label("Workspace layout", exact=True).select_option("research")
            first, second = page.get_by_label("First document"), page.get_by_label("Second document")
            expect(first.locator("option")).to_have_count(6)
            expect(first.locator("option").filter(has_text="Reference")).to_have_count(0)
            title_lookup = page.get_by_role("searchbox", name="Document title contains")
            title_lookup.fill("Excluded comparison source")
            title_lookup.press("Enter")
            expect(page.get_by_text("No matching document titles.", exact=True)).to_be_visible()
            title_lookup.fill("rEfEReNCe")
            title_lookup.press("Enter")
            expect(page.get_by_text("1 matching document choice is available.", exact=True)).to_be_visible()
            expect(first.locator("option")).to_have_count(7)
            expect(second.locator("option")).to_have_count(7)
            first.select_option(label="Reference")
            initial_choice = first.input_value()
            more = page.get_by_role("button", name="Load more documents")
            more.press("Enter")
            expect(first.locator("option").nth(19)).to_be_attached()
            expect(more).to_be_visible()
            more.press("Enter")
            expect(more).to_be_hidden()
            compare_status = page.get_by_role("status").filter(has_text="29 of 29 documents available")
            expect(compare_status).to_be_focused()
            expect(first.locator("option")).to_have_count(29)
            expect(second.locator("option")).to_have_count(29)
            expect(first.locator("option").filter(has_text="Excluded comparison source")).to_have_count(0)
            expect(first).to_have_value(initial_choice)
            first.select_option(label="Reference")
            second.select_option(label="New reading")
            page.get_by_role("button", name="Compare documents").click()
            expect(page.locator('.change-line[data-change="added"]').first).to_be_visible()
            page.get_by_role("button", name="Metadata changes").click()
            expect(page.locator('.document-table tr[data-change="changed"]').first).to_be_visible()
            page.get_by_role("button", name="Extracted claims", exact=True).click()
            expect(page.get_by_text("Extracted · The reading changed.", exact=True)).to_be_visible()
            page.get_by_role("button", name="Structured data").click()
            expect(page.get_by_role("cell", name="45, estimated", exact=True)).to_be_visible()
            tables = page.evaluate(r"""() => {
                const fixture = (format, body, segments = []) =>
                    ({examination:{metadata:{format}}, body, details:{processing:{segments}}});
                const cells = 'Worksheet 1\u000aA1 Label\u0009B1 45';
                return [
                    [...structuredEntries(fixture("tsv", "Label\u0009Value\u000aAlpha\u000945"))],
                    [...structuredEntries(fixture("json", '{"row":{"units":45,"ok":true}}'))],
                    [...structuredEntries(fixture("xlsx", cells,
                        [{part:"xl/worksheets/sheet1.xml", start:0, end:cells.length}]))],
                ];
            }""")
            self.assertIn(["Row 2 · Column 2", "45"], tables[0])
            self.assertIn(["$/row/units", "45"], tables[1])
            self.assertIn(["xl/worksheets/sheet1.xml · B1", "45"], tables[2])
            page.set_viewport_size({"width": 390, "height": 844})
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
            self.assertTrue(all("example.invalid" not in url for url in requests))
            page.get_by_role("button", name="Modules", exact=True).click()
            page.locator('nav button[data-view="board"]').click()
            page.get_by_label("Saved boards").select_option(board)
            page.get_by_role("button", name="Preview image").click()
            expect(page.locator(".board-card").get_by_role("img", name="Verified image preview")).to_be_visible()
            page.get_by_role("button", name="Modules", exact=True).click()
            page.locator('nav button[data-view="documents"]').click()
            page.get_by_role("button", name="GIF frames", exact=True).click()
            inspector.get_by_role("button", name="Show GIF preview").press("Enter")
            play = inspector.get_by_role("button", name="Play GIF once")
            start_gif_and_activate(page, play.element_handle(), page.get_by_role("button", name="Lock", exact=True))
            expect(page.locator("#results")).to_be_empty()
            self.assertTrue(page.evaluate("activeGifPlayback === undefined"))
            browser.close()
        print("Document examination and scoped PDF page navigation verified")
        print("Chromium rendered an authenticated JPEG preview in the inspector and on a board")

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_edit_dashboard_and_compare_documents(self):
        from playwright.sync_api import expect, sync_playwright

        bearer = {"Authorization": "Bearer " + self.token}
        access = {"passphrase": "synthetic dashboard browser passphrase"}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **bearer)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Workspace fixture")["vault"]
        selected = call("compartment-create", name="Workspace owner", classification=0)["id"]
        other = call("compartment-create", name="Separate scope", classification=2)["id"]
        call("import-text", compartment=selected, title="First source", source="First comparison body")
        call("import-text", compartment=selected, title="Second source", source="Second comparison body")
        call("import-text", compartment=other, title="Other source", source="Excluded comparison body")

        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 820})
            self.open_workstation(page)

            def unlock():
                page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
                page.get_by_role("button", name="Unlock vault").click()
                expect(page.locator("#lock-state")).to_have_text("UNLOCKED")
                page.locator("#compartment").select_option(selected)

            unlock()
            layout = page.get_by_label("Workspace layout", exact=True)
            layout.select_option("analyst")
            expect(page.get_by_role("heading", name="Document comparison")).to_be_visible()
            expect(page.get_by_label("First document").locator("option")).to_have_count(2)
            page.get_by_role("button", name="Compare documents").click()
            expect(page.get_by_text("First comparison body", exact=True)).to_be_visible()
            expect(page.get_by_text("Second comparison body", exact=True)).to_be_visible()
            layout.select_option("minimal")
            expect(page.locator(".dashboard-grid > [data-panel]")).to_have_count(2)
            page.get_by_role("button", name="Edit layout").click()
            editor = page.get_by_role("dialog", name="Edit dashboard layout")
            editor.get_by_label("Layout name").fill("Field workspace")
            editor.get_by_label("Notebook", exact=True).uncheck()
            editor.get_by_label("Vault status", exact=True).check()
            position = editor.locator(".layout-choice").evaluate_all(
                "(rows) => rows.findIndex(row => row.dataset.panel === 'vault')")
            for _ in range(position):
                editor.get_by_role("button", name="Move Vault status up", exact=True).click()
            editor.get_by_label("Vault status width").select_option("full")
            editor.get_by_role("button", name="Save layout").click()
            expect(editor).to_be_hidden()
            expect(layout.locator("option:checked")).to_have_text("Field workspace")
            panels = page.locator(".dashboard-grid > [data-panel]")
            self.assertEqual(panels.evaluate_all(
                "(panels) => panels.map(panel => [panel.dataset.panel, panel.dataset.width])"),
                [["vault", "full"], ["documents", "half"]])

            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="Edit layout").click()
            expect(editor.get_by_label("Layout name")).to_have_value("Field workspace")
            self.assertTrue(editor.evaluate("node => node.scrollWidth <= node.clientWidth"))
            page.keyboard.press("Escape")
            expect(page.locator("#layout-editor")).to_be_empty()
            page.get_by_role("button", name="Lock", exact=True).click()
            expect(page.locator("#results")).to_be_empty()
            unlock()
            expect(layout.locator("option:checked")).to_have_text("Field workspace")
            page.locator("#compartment").select_option(other)
            expect(layout).to_have_value("operations")
            expect(layout.locator('option:has-text("Field workspace")')).to_have_count(0)
            page.locator("#compartment").select_option(selected)
            expect(layout.locator("option:checked")).to_have_text("Field workspace")
            page.get_by_role("button", name="Restore default layout").click()
            expect(layout).to_have_value("operations")
            layout.select_option(label="Field workspace")
            expect(layout.locator("option:checked")).to_have_text("Field workspace")
            page.get_by_role("button", name="Edit layout").click()
            page.once("dialog", lambda confirmation: confirmation.accept())
            editor.get_by_role("button", name="Delete saved layout").click()
            expect(layout).to_have_value("operations")
            expect(layout.locator('option:has-text("Field workspace")')).to_have_count(0)
            browser.close()

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1", "set CITADEL_BROWSER_TEST=1")
    def test_browser_create_import_search_and_lock(self):
        from playwright.sync_api import expect, sync_playwright

        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 820})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            self.open_workstation(page)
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
            page.get_by_label("Search mode").select_option("full-text")
            search_query = page.get_by_role("searchbox")
            search_button = page.get_by_role("button", name="Search", exact=True)
            search_query.fill("instrument unavailable")
            with operation_response(page, "search"):
                search_button.click()
            expect(page.locator("#search-summary")).to_have_text("No records matched your search.")
            search_query.fill("units instrument")
            with operation_response(page, "search"):
                search_button.click()
            expect(page.locator("#search-summary")).to_have_text("Showing records 1 to 1 of 1.")
            expect(page.locator("#results").get_by_text("The synthetic instrument measured 42 units.")).to_be_visible()
            page.get_by_role("button", name="Meridian calibration").click()
            expect(page.locator(".record-model")).to_contain_text("Operator import")
            expect(page.locator(".record-view h2")).to_be_focused()
            expect(page.get_by_role("button", name="Verify original")).to_be_visible()
            page.get_by_role("button", name="Verify original").click()
            expect(page.locator("#announcement")).to_have_text("Original verified.")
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
            attempts = []
            refuse_search = True

            def busy_search(route):
                if route.request.post_data_json["operation"] != "search":
                    route.continue_()
                    return
                attempts.append(time.monotonic())
                if refuse_search or len(attempts) == 1:
                    route.fulfill(status=429, headers={"Retry-After": "1"},
                                  json={"ok": False, "code": "busy", "error": "Synthetic busy response"})
                else:
                    route.continue_()

            page.route("**/api/v1/operations", busy_search)
            page.get_by_role("button", name="Search", exact=True).click()
            expect(page.locator("#search-summary")).to_have_text("Workstation busy. Retrying search.")
            cancel.click()
            expect(cancel).to_be_hidden()
            expect(page.locator("#search-summary")).to_have_text("Search canceled.")
            page.wait_for_timeout(1100)
            self.assertEqual(len(attempts), 1)

            refuse_search = False
            attempts.clear()
            page.get_by_role("button", name="Search", exact=True).click()
            expect(page.locator("mark").first).to_have_text("upload marker", timeout=BROWSER_ASSERTION_MS)
            expect(cancel).to_be_hidden()
            self.assertEqual(len(attempts), 2)
            self.assertGreaterEqual(attempts[1] - attempts[0], 1)

            refuse_search = True
            attempts.clear()
            page.get_by_role("button", name="Search", exact=True).click()
            expect(page.locator("#announcement")).to_have_text("Synthetic busy response")
            expect(cancel).to_be_hidden()
            expect(page.locator("#search-summary")).to_have_text("")
            self.assertEqual(len(attempts), 2)
            page.unroute("**/api/v1/operations", busy_search)
            page.get_by_role("button", name="Search", exact=True).click()
            expect(page.locator("mark").first).to_have_text("upload marker", timeout=BROWSER_ASSERTION_MS)
            page.get_by_role("button", name="Terminal", exact=True).click()
            page.get_by_label("Command", exact=True).select_option("search")
            page.get_by_label("Proposal source").select_option("agent-proposal")
            page.get_by_label("Search query").fill("upload marker")
            page.get_by_role("button", name="Review command", exact=True).click()
            expect(page.get_by_text("Agent proposal · operator approval required", exact=True)).to_be_visible()
            expect(page.get_by_text("records.read", exact=True)).to_be_visible()
            expect(page.locator(".terminal-review").get_by_text("Disabled", exact=True)).to_be_visible()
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
            page.locator('nav button[data-view="search"]').click()
            attempts.clear()
            page.route("**/api/v1/operations", busy_search)
            page.get_by_role("searchbox").fill("upload marker")
            page.get_by_role("button", name="Search", exact=True).click()
            expect(page.locator("#search-summary")).to_have_text("Workstation busy. Retrying search.")
            page.get_by_role("button", name="Lock", exact=True).click()
            expect(page.locator("#lock-state")).to_have_text("LOCKED")
            expect(page.get_by_role("button", name="Cancel search")).to_be_hidden()
            expect(page.get_by_text("The synthetic instrument measured 42 units.")).to_have_count(0)
            page.wait_for_timeout(1100)
            self.assertEqual(len(attempts), 1)
            page.unroute("**/api/v1/operations", busy_search)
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
            expect(page.locator("#announcement")).to_contain_text("Vault locked down")
            expect(page.get_by_role("button", name="Unlock vault", exact=True)).to_be_disabled()
            self.assertNotIn("#", page.url)
            self.assertEqual(errors, [])
            browser.close()

    @unittest.skipUnless(os.environ.get("CITADEL_BROWSER_TEST") == "1" and CHROME.exists(),
                         "requires local Chrome and CITADEL_BROWSER_TEST=1")
    def test_browser_graph_progressive_pages(self):
        from playwright.sync_api import expect, sync_playwright

        access = {"passphrase": "synthetic progressive graph passphrase"}
        authorization = {"Authorization": "Bearer " + self.token}

        def call(operation, **fields):
            status, _, body = self.post({"operation": operation, **access, **fields}, **authorization)
            self.assertEqual(status, 200, body)
            return json.loads(body)["result"]

        access["vault"] = call("vault-create", name="Graph benchmark")["vault"]
        compartment = call("compartment-create", name="Graph fixture", classification=0)["id"]
        isolated = call("compartment-create", name="Empty graph", classification=0)["id"]
        identifiers = [
            call("record-add", compartment=compartment, kind="entity", title=f"Graph fixture {i:02}")["id"]
            for i in range(28)
        ]
        for i in range(4):
            pair = identifiers[20 + i * 2:22 + i * 2]
            call("record-add", compartment=compartment, kind="relationship", title=f"Graph link {i}",
                 refs=pair, details={"from": pair[0], "to": pair[1], "relation": "observed with"})
        backup_home = tempfile.TemporaryDirectory(prefix="citadel-graph-backup-")
        self.addCleanup(backup_home.cleanup)
        backup = subprocess.run([REPO / "citadel", "request"], capture_output=True, text=True, check=True, timeout=30,
                                input=json.dumps({**access, "operation": "backup-create", "destination": backup_home.name}) + "\n",
                                env={**os.environ, "CITADEL_HOME": self.tmp.name})
        self.assertTrue(json.loads(backup.stdout)["result"]["status_recorded"])
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            self.open_workstation(page)
            expect(page.locator("#access")).not_to_have_attribute("inert", "")
            page.locator("#vault").select_option(access["vault"])
            page.locator("#unlock").get_by_label("Passphrase", exact=True).fill(access["passphrase"])
            with page.expect_response(lambda response: response.request.method == "POST" and
                                      response.request.post_data_json.get("operation") == "vault-unlock") as unlocking:
                page.get_by_role("button", name="Unlock vault").click()
            self.assertTrue(unlocking.value.ok, unlocking.value.status)
            expect(page.locator("#workstation")).not_to_have_attribute("inert", "")
            page.locator("#compartment").select_option(compartment)
            page.get_by_role("heading", name="Recent records", exact=True).wait_for()

            def measure(selector, label):
                return page.evaluate("""({selector, label}) => new Promise((resolve, reject) => {
                    const target = document.querySelector("#results");
                    const start = performance.now();
                    const timeout = setTimeout(() => {
                        observer.disconnect();
                        reject(new Error("graph view did not become ready"));
                    }, 10000);
                    const observer = new MutationObserver(() => {
                        const graph = target.querySelector(".network-picture");
                        const range = target.querySelector(".search-pages span");
                        if (!graph || range?.textContent !== label) return;
                        clearTimeout(timeout);
                        observer.disconnect();
                        requestAnimationFrame(() => requestAnimationFrame(() => resolve(performance.now() - start)));
                    });
                    observer.observe(target, {subtree: true, childList: true, characterData: true});
                    document.querySelector(selector).click();
                })""", {"selector": selector, "label": label})

            opened = measure('nav button[data-view="graph"]', "Graph entries 1–24")
            expect(page.get_by_text("Graph link 3", exact=True)).to_be_visible()
            expect(page.get_by_text("Graph fixture 00", exact=True)).to_have_count(0)
            lengths = []
            repeats = 7 if os.environ.get("CITADEL_GRAPH_BENCHMARK") == "1" else 1
            for _ in range(repeats):
                lengths.append(measure(".search-pages button:last-child", "Graph entries 25–32"))
                expect(page.get_by_role("button", name="Next graph page")).to_be_disabled()
                expect(page.get_by_text("Graph fixture 00", exact=True)).to_be_visible()
                expect(page.get_by_text("Graph link 3", exact=True)).to_have_count(0)
                measure(".search-pages button:first-child", "Graph entries 1–24")
            page.locator("#compartment").select_option(isolated)
            expect(page.get_by_text("No records for this dataset.")).to_be_visible()
            expect(page.locator(".network-picture")).to_have_count(0)
            expect(page.get_by_role("button", name="Next graph page")).to_be_hidden()
            page.locator('nav button[data-view="diagnostics"]').click()
            expect(page.get_by_role("heading", name="Local runtime status")).to_be_visible()
            expect(page.get_by_text("Runtime memory footprint", exact=True)).to_be_visible()
            expect(page.get_by_text("Last completed backup", exact=True)).to_be_visible()
            activity_count = page.get_by_text("Compartment activity events since backup", exact=True).locator(
                "xpath=following-sibling::dd[1]")
            expect(activity_count).to_have_text("0")
            page.get_by_role("button", name="Run scoped checks").click()
            check_summary = page.get_by_text("Last completed backup", exact=True).locator("..")
            history = page.get_by_role("heading", name="Diagnostic check history").locator("..")
            expect(check_summary.get_by_text("Verified", exact=True)).to_have_count(3)
            expect(history.get_by_text("Verified", exact=True)).to_have_count(3)
            if os.environ.get("CITADEL_GRAPH_BENCHMARK") == "1":
                print(json.dumps({"chrome_version": browser.version, "viewport": [1440, 960],
                                  "graph_items": 32, "page_size": 24, "opened_ms": round(opened, 3),
                                  "next_page_ms": [round(sample, 3) for sample in lengths]}))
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



class WorkstationTestRunner(unittest.TextTestRunner):
    def __init__(self, **kwargs):
        # Eval's output checks retain stdout, including the unittest failure report.
        super().__init__(stream=sys.stdout, **kwargs)

    def run(self, test):
        with redirect_stdout(StringIO()) as output:
            result = super().run(test)
        # Publish completion markers only after the fixture and its cleanup have succeeded.
        stream = sys.stdout if result.wasSuccessful() else sys.stderr
        stream.write(output.getvalue())
        return result


if __name__ == "__main__":
    unittest.main(testRunner=WorkstationTestRunner, verbosity=2)
