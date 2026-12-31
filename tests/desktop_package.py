"""Verify a macOS development package with a disposable synthetic vault."""
import argparse
import base64
import hashlib
import json
import os
import plistlib
import select
import signal
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
import time
import unicodedata

from integration import (
    REPO, jpeg_scan_pdf, mail_fixture, markup_datasets, movie_fixture, office_bundle, saved_page_archive, saved_page_fixture,
    source_citation_fixtures, structured_fixtures, synthetic_pdf, wave_fixture, word_document, zip_bundle,
)
from workstation import tiff_fixture


def verify_abrupt_parent_exit(launcher, environment):
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    starter = """
import json, os, signal, subprocess, sys
os.environ["CITADEL_DESKTOP_PARENT"] = str(os.getpid())
listener = subprocess.Popen([sys.argv[1], "--json", "start", sys.argv[2]],
                            start_new_session=True)
print(json.dumps({"listener_pid": listener.pid}), flush=True)
signal.pause()
"""
    with subprocess.Popen([os.sys.executable, "-c", starter, launcher, str(port)],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, env=environment) as supervisor:
        listener = None
        try:
            assert select.select([supervisor.stdout], [], [], 15)[0]
            listener = json.loads(supervisor.stdout.readline())["listener_pid"]
            # TextIO can already hold the second line after reading the first.
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                with socket.socket() as probe:
                    if probe.connect_ex(("127.0.0.1", port)) == 0:
                        break
                time.sleep(0.05)
            else:
                raise AssertionError("Managed listener did not start")
            supervisor.kill()
            supervisor.wait(timeout=5)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                with socket.socket() as probe:
                    if probe.connect_ex(("127.0.0.1", port)) != 0:
                        return
                time.sleep(0.05)
            raise AssertionError("Managed listener outlived its parent")
        finally:
            if supervisor.poll() is None:
                supervisor.kill()
                supervisor.wait(timeout=5)
            if listener is not None:
                try:
                    os.killpg(listener, signal.SIGTERM)
                except ProcessLookupError:
                    pass


def main():
    if not __debug__:
        raise SystemExit("Run desktop verification with Python assertions enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("--expect-runtime-sha256", type=str.lower, metavar="SHA256")
    parser.add_argument("--expect-ocr", action="store_true")
    parser.add_argument("--expect-notices", action="store_true")
    parser.add_argument("--expect-lock-events", action="store_true")
    args = parser.parse_args()
    contents = args.app.resolve(strict=True) / "Contents"
    resources = contents / "Resources"
    manifest = json.loads((resources / "manifest.json").read_text())
    observed = {path.relative_to(contents).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in contents.rglob("*") if path.is_file() and path != resources / "manifest.json"}
    if observed != manifest["sha256"]:
        raise SystemExit("Package file manifest did not verify")
    if manifest["architecture"] == "arm64":
        for name in observed:
            if name.startswith(("Frameworks/", "Resources/workstation/.build/")):
                subprocess.run(["/usr/bin/codesign", "--verify", "--strict", contents / name],
                               check=True, timeout=45)
    if args.expect_runtime_sha256 is not None and observed.get("Resources/bin/kujo") != args.expect_runtime_sha256:
        raise SystemExit("Packaged Kujo executable did not match the expected SHA-256")
    if "workstation_inventory_sha256" in manifest:
        inventory = (REPO / "scripts/workstation-files.txt").read_bytes()
        prefix = "Resources/workstation/"
        packaged_sources = {name.removeprefix(prefix) for name in observed
                            if name.startswith(prefix) and not name.startswith(prefix + ".build/")}
        assert packaged_sources == set(inventory.decode("utf-8").splitlines())
        assert manifest["workstation_inventory_sha256"] == hashlib.sha256(inventory).hexdigest()
    native_versions = manifest["native_versions"]
    assert set(native_versions).issubset(manifest["libraries"])
    for component in ("libarchive", "libsodium"):
        assert len([name for name in native_versions if name.startswith(component + ".")]) == 1
    notices = manifest.get("third_party_notices", {})
    components = set(manifest["libraries"]) | {"kujo"}
    if args.expect_ocr:
        components.add("eng.traineddata")
        assert len(manifest["ocr_model_sha256"]) == 64
        assert manifest["ocr_model_sha256"] == manifest["source_dependency_sha256"]["eng.traineddata"]
    if args.expect_notices or notices:
        assert set(notices) == components
        assert notices["kujo"]["source_sha256"] == observed["Resources/bin/kujo"]
        for name, entry in notices.items():
            assert entry["source"]
            if "source_dependency_sha256" in manifest:
                assert entry["source_sha256"] == manifest["source_dependency_sha256"][name]
            assert entry["files"] and all(path.startswith(f"Resources/Notices/{name}/") and path in observed
                                          for path in entry["files"])
    workstation = resources / "workstation"
    yaml_libraries = [name for name in manifest["libraries"] if name.startswith("libyaml-")]
    assert len(yaml_libraries) == 1
    host = workstation / ".build/citadel-host"
    yaml_path = os.path.relpath(contents / "Frameworks" / yaml_libraries[0], host.parent)
    linked = subprocess.check_output(["/usr/bin/otool", "-L", host], text=True, timeout=20)
    assert f"@loader_path/{yaml_path} (" in linked
    assert (workstation / ".build/citadel-ocr-worker").is_file() == args.expect_ocr
    with tempfile.TemporaryDirectory(prefix="citadel-bundle-") as private:
        directory = Path(private)
        home = directory / "vaults"
        credentials = {"passphrase": "synthetic packaged vault passphrase"}
        environment = {"HOME": os.environ["HOME"], "TMPDIR": private,
                       "CITADEL_HOME": str(home), "PATH": str(resources / "bin") + ":/usr/bin:/bin"}

        version = json.loads(subprocess.check_output(
            [workstation / "citadel", "--json", "version"], env=environment, timeout=30
        ))["result"]["application_version"]
        assert manifest["version"] == version
        info = plistlib.loads((contents / "Info.plist").read_bytes())
        assert info["CFBundleShortVersionString"] == version.split("-", 1)[0]

        def call(operation, **fields):
            payload = {"operation": operation, **credentials, **fields}
            result = subprocess.run([workstation / "citadel", "request"], text=True, capture_output=True,
                                    input=json.dumps(payload) + "\n", env=environment, timeout=30)
            outcome = json.loads(result.stdout)
            if result.returncode or not outcome["ok"]:
                raise RuntimeError(f"Packaged CLI operation failed: {operation}")
            return outcome["result"]

        credentials["vault"] = call("vault-create", name="Packaged synthetic vault")["vault"]
        scope = call("compartment-create", name="Document worker fixture", classification=1)["id"]
        folder = directory.resolve() / "batch"
        (folder / "nested").mkdir(parents=True)
        (folder / "first.txt").write_text("Packaged batch first document")
        (folder / "nested" / "second.txt").write_text("Packaged batch second document")
        batch = call("import-directory", compartment=scope, source=str(folder))
        assert [record["details"]["intake"]["relative_path"] for record in batch["records"]] == [
            "first.txt", "nested/second.txt"]
        archive = directory.resolve() / "reference.zip"
        archive.write_bytes(zip_bundle([("reports/café.txt", "Packaged archive reference")]))
        intake = call("import-archive", compartment=scope, source=str(archive))
        original, member = intake["records"]
        assert original["id"] == intake["archive_id"]
        assert unicodedata.normalize("NFC", member["details"]["intake"]["relative_path"]) == "reports/café.txt"
        assert call("evidence-verify", compartment=scope, id=member["id"])["archive_verified"]
        email = call("import-selected-file", compartment=scope, title="Packaged mail", filename="survey.eml",
                     source=base64.b64encode(mail_fixture()).decode())
        assert email["details"]["processing"]["processor"] == "eml-text/v1"
        assert call("evidence-verify", compartment=scope, id=email["id"])["verified"]
        for filename, payload, processor in (
            ("survey.wav", wave_fixture(), "wav-metadata/v1"),
            ("survey.mp4", movie_fixture(), "mp4-metadata/v1"),
        ):
            media = call("import-selected-file", compartment=scope, title=filename, filename=filename,
                         source=base64.b64encode(payload).decode())
            assert media["details"]["processing"]["processor"] == processor
            assert call("evidence-verify", compartment=scope, id=media["id"])["verified"]
            if filename.endswith(".wav"):
                audio = call("document-preview", compartment=scope, id=media["id"])
                assert (audio["type"], audio["sample_rate"], audio["end_frame"]) == ("audio/wav", 8000, 8000)
                assert base64.b64decode(audio["encoded"], validate=True)[8:16] == b"WAVEfmt "
        movie_bytes = (REPO / "fixtures/media/synthetic.mp4").read_bytes()
        movie = call("import-selected-file", compartment=scope, title="Packaged video", filename="preview.mp4",
                     source=base64.b64encode(movie_bytes).decode())
        playback = call("document-preview", compartment=scope, id=movie["id"])
        playback_bytes = base64.b64decode(playback["encoded"], validate=True)
        assert playback["type"] == "video/mp4" and playback_bytes[4:8] == b"ftyp"
        assert hashlib.sha256(playback_bytes).hexdigest() == playback["preview_sha256"]
        assert playback["original_sha256"] == hashlib.sha256(movie_bytes).hexdigest()
        webpage = call("import-selected-file", compartment=scope, title="Packaged saved page", filename="survey.mhtml",
                       source=base64.b64encode(saved_page_archive(saved_page_fixture())).decode())
        assert webpage["details"]["processing"]["processor"] == "mhtml-text/v1"
        assert call("evidence-verify", compartment=scope, id=webpage["id"])["verified"]
        for extension, text in zip(("json", "csv", "xml", "yaml"), structured_fixtures() + markup_datasets()):
            dataset = call("import-selected-file", compartment=scope, title=f"Packaged {extension}",
                           filename=f"survey.{extension}", source=base64.b64encode(text.encode()).decode())
            assert dataset["details"]["processing"]["processor"] == f"{extension}-structured/v1"
            assert call("evidence-verify", compartment=scope, id=dataset["id"])["verified"]
        for extension, text, processor in zip(("md", "py"), source_citation_fixtures(),
                                               ("markdown-sections/v1", "source-code-lines/v1")):
            original = call("import-selected-file", compartment=scope, title=f"Packaged {extension}",
                            filename=f"survey.{extension}", source=base64.b64encode(text.encode()).decode())
            assert original["details"]["processing"]["processor"] == processor
            assert call("evidence-verify", compartment=scope, id=original["id"])["verified"]
        document = directory / "synthetic.docx"
        document.write_bytes(office_bundle("docx", [("word/document.xml", word_document("Synthetic package receipt"))]))
        imported = call("import-file", compartment=scope, title="Packaged Office original", source=str(document))
        assert imported["details"]["processing"]["processor"] == "ooxml-docx/v1"
        proof = call("evidence-verify", compartment=scope, id=imported["id"])
        assert proof["verified"]
        pdf = synthetic_pdf(["Synthetic packaged PDF text"])
        imported_pdf = call("import-selected-file", compartment=scope, title="Packaged PDF original",
                            filename="synthetic.pdf", source=base64.b64encode(pdf).decode())
        pdf_receipt = imported_pdf["details"]["processing"]
        assert pdf_receipt["processor"] == "pdfkit-text/v1" and pdf_receipt["status"] == "extracted"
        assert call("evidence-verify", compartment=scope, id=imported_pdf["id"])["verified"]
        raster = call("document-preview", compartment=scope, id=imported_pdf["id"], page=1)
        assert (raster["page"], raster["pages"], raster["type"]) == (1, 1, "image/png")
        assert base64.b64decode(raster["encoded"], validate=True).startswith(b"\x89PNG\r\n\x1a\n")
        image = (REPO / "fixtures/ocr/calibration.jpg").read_bytes()
        original_image = call("import-selected-file", compartment=scope, title="Packaged image original",
                              filename="synthetic.jpeg", source=base64.b64encode(image).decode())
        thumbnail = call("document-preview", compartment=scope, id=original_image["id"])
        assert thumbnail["rendered"] and thumbnail["type"] == "image/png"
        assert base64.b64decode(thumbnail["encoded"], validate=True).startswith(b"\x89PNG\r\n\x1a\n")
        assert call("evidence-verify", compartment=scope, id=original_image["id"])["verified"]
        tiff = call("import-selected-file", compartment=scope, title="Packaged TIFF original",
                    filename="synthetic.tiff", source=base64.b64encode(tiff_fixture()).decode())
        default_raster = call("document-preview", compartment=scope, id=tiff["id"])
        for page in (1, 2):
            selected = call("document-preview", compartment=scope, id=tiff["id"], image_page=page)
            assert (selected["page"], selected["pages"], selected["type"], selected["rendered"]) == (
                page, 2, "image/png", True)
            png = base64.b64decode(selected["encoded"], validate=True)
            assert png.startswith(b"\x89PNG\r\n\x1a\n")
            width, height = struct.unpack(">II", png[16:24])
            assert (width > height) == (page == 1) and width != height
            if page == 1:
                assert selected["encoded"] == default_raster["encoded"]
        assert call("evidence-verify", compartment=scope, id=tiff["id"])["verified"]
        rules = {"compartment": scope, "id": imported_pdf["id"], "literals": ["packaged PDF"], "title": "Reviewed copy"}
        redaction = call("document-redaction-preview", **rules)
        assert redaction["text"].strip() == "Synthetic [REDACTED] text"
        copy = call("document-redaction-save", **rules, confirmed=True, review_sha256=redaction["receipt"]["review_sha256"])
        assert call("document-redaction-verify", compartment=scope, id=copy["id"])["source_verified"]
        scanner_pdf = jpeg_scan_pdf()
        scanned_pdf = call("import-selected-file", compartment=scope, title="Packaged JPEG scan", filename="scan.pdf",
                           source=base64.b64encode(scanner_pdf).decode(), ocr=args.expect_ocr)
        scanner_raster = call("document-preview", compartment=scope, id=scanned_pdf["id"], page=1)
        assert base64.b64decode(scanner_raster["encoded"], validate=True).startswith(b"\x89PNG\r\n\x1a\n")
        if args.expect_ocr:
            assert scanned_pdf["details"]["processing"]["ocr"] == "extracted"
            scanned_document = call("inspect", compartment=scope, id=scanned_pdf["id"])
            assert "MERIDIAN CALIBRATION 42" in scanned_document["body"]
        mask = {"compartment": scope, "id": scanned_pdf["id"], "format": "pdf",
                "regions": [{"page": 1, "x": 0, "y": 4000, "width": 10000, "height": 2000}]}
        masked = call("document-redaction-preview", **mask)
        raster_copy = call("document-redaction-save", **mask, confirmed=True,
                           review_sha256=masked["receipt"]["review_sha256"])
        assert call("document-redaction-verify", compartment=scope, id=raster_copy["id"])["source_verified"]
        scan = (REPO / "fixtures/ocr/calibration.png").read_bytes()
        imported_scan = call("import-selected-file", compartment=scope, title="Packaged OCR evidence", filename="calibration.png",
                             source=base64.b64encode(scan).decode(), ocr=True)
        ocr_status = imported_scan["details"]["processing"]["ocr"]
        assert ocr_status == ("extracted" if args.expect_ocr else "unavailable"), ocr_status
        if args.expect_ocr:
            scanned = call("inspect", compartment=scope, id=imported_scan["id"])
            assert "MERIDIAN CALIBRATION 42" in scanned["body"]
            oriented = (REPO / "fixtures/ocr/calibration-right-bottom.jpg").read_bytes()
            camera_scan = call("import-selected-file", compartment=scope, title="Packaged oriented camera scan",
                               filename="camera.jpg", source=base64.b64encode(oriented).decode(), ocr=True)
            camera_receipt = camera_scan["details"]["processing"]
            assert camera_receipt["ocr"] == "extracted"
            assert camera_receipt["source_sha256"] == hashlib.sha256(oriented).hexdigest()
            assert call("inspect", compartment=scope, id=camera_scan["id"])["body"].strip() == "MERIDIAN CALIBRATION 42"
            assert call("evidence-verify", compartment=scope, id=camera_scan["id"])["verified"]
        assert call("evidence-verify", compartment=scope, id=imported_scan["id"])["verified"]
        desktop_events = ("sleep", "session", "screen") if args.expect_lock_events else ()
        for event in (None, *desktop_events):
            flags = ["--verify-lock", event] if event else ["--verify"]
            result = subprocess.run([contents / "MacOS/Citadel", *flags], text=True, capture_output=True,
                                    env=environment, timeout=40)
            if result.returncode:
                reason = next((line for line in result.stderr.splitlines()
                               if line.startswith("Citadel desktop verification failed")), "No desktop receipt")
                raise RuntimeError(f"{event or 'normal close'}: {reason}")
            desktop = json.loads(result.stdout)
            assert desktop["webview_loaded"] and desktop["listener_stopped"] and desktop["listener_group_isolated"]
            assert desktop["protected_state_discarded"] and desktop["system_lock_triggered"] == bool(event)
            assert desktop["system_lock_settings_verified"] == bool(event)
            with socket.socket() as probe:
                probe.settimeout(2)
                assert probe.connect_ex(("127.0.0.1", desktop["port"])) != 0
        verify_abrupt_parent_exit(workstation / "citadel", environment)
        assert call("verify")["objects_verified"] == 23 + int(args.expect_ocr)
        semantic_scope = call("compartment-create", name="Packaged semantic fixture", classification=2)["id"]
        original = call("import-text", compartment=semantic_scope, title="Operating room notes",
                        source="Doctors perform surgery and nurses monitor recovery.")
        assert call("semantic-refresh", compartment=semantic_scope, confirmed=True)["complete"] == 1
        semantic = call("search", compartment=semantic_scope, mode="semantic", query="Surgeons operate on injured patients.")
        assert semantic["hits"][0]["id"] == original["id"]
        assert semantic["hits"][0]["source"]["original_sha256"] == original["object"]["sha256"]
        report_scope = call("compartment-create", name="Packaged report fixture", classification=0)["id"]
        report = call("report-create", compartment=report_scope, type="daily", title="Packaged report · Café")["id"]
        for revision, state in enumerate(("in-review", "approved")):
            call("report-review", compartment=report_scope, id=report, state=state,
                 expected_revision=revision, confirmed=True)
        ticket = call("report-export-propose", compartment=report_scope, id=report, format="pdf",
                      destination="local-stdout")
        exported = call("report-export-approve", compartment=report_scope, id=ticket["id"], sha256=ticket["sha256"],
                        format="pdf", destination="local-stdout")
        pdf = base64.b64decode(exported["payload"], validate=True)
        assert exported["payload"] == ticket["preview"] and pdf.startswith(b"%PDF-")
        assert exported["sha256"] == hashlib.sha256(pdf).hexdigest()
        imported = call("import-selected-file", compartment=report_scope, title="Packaged PDF copy",
                        filename="report.pdf", source=exported["payload"])
        assert "Packaged report · Café" in call("inspect", compartment=report_scope, id=imported["id"])["body"]
        excerpt = "Meridian water level 47."
        evidence = synthetic_pdf(["", excerpt])
        original = call("import-selected-file", compartment=report_scope, title="Packaged survey notes",
                        filename="survey.pdf", classification=0, source=base64.b64encode(evidence).decode())
        for name in ("analyst", "model_worker", "model_probe"):
            assert not (workstation / "src" / (name + ".kujo")).exists()
        assert "analyst" not in (workstation / "src/api_contract.kujo").read_text()
        for op, fields in [("compartment-policy", {"model_enabled": True}),
                           ("analyst-profile", {}), ("analyst-propose", {}),
                           ("analyst-review", {}), ("analyst-approve", {}),
                           ("diagnostics-provider-probe", {"confirmed": True})]:
            try:
                call(op, compartment=report_scope, **fields)
            except RuntimeError:
                continue
            raise AssertionError(f"Unexpected live provider operation: {op}")
        planned = call("source-excerpts", compartment=report_scope, query=excerpt)

        citation, = planned["sources"]
        assert citation["id"] == original["id"] and citation["excerpt"] == excerpt
        source = citation["source"]
        assert source["original_sha256"] == hashlib.sha256(evidence).hexdigest()
        assert (source["part"], source["part_start"], source["part_end"]) == ("Page 2", 0, len(excerpt))

        demo_backup = directory / "demo-backup"
        demo_backup.mkdir(mode=0o700)
        demo_environment = {**environment, "CITADEL_HOME": str(directory / "demo-vaults")}
        result = subprocess.run([workstation / "citadel", "--json", "demo", "--backup-to", demo_backup],
                                text=True, capture_output=True, env=demo_environment, timeout=60, check=True)
        demo = json.loads(result.stdout)["result"]
        primary, _ = demo["vaults"]
        backup = demo["backup_verification"]
        assert demo["mode"] == "synthetic" and backup["health"] == "verified" and backup["objects_verified"] >= 3
        assert (demo_backup / primary / "backup-manifest.json").is_file()
    print(json.dumps({"manifest_files_verified": len(observed), "runtime": manifest["runtime"],
                      "architecture": manifest["architecture"], "libraries": manifest["libraries"],
                      "native_versions": native_versions,
                      "notice_components_verified": len(notices),
                      "ocr_model_sha256": manifest.get("ocr_model_sha256"),
                      "desktop_lock_events_verified": list(desktop_events),
                      "packaged_office_worker_verified": True, "packaged_pdf_worker_verified": True,
                      "packaged_pdf_preview_verified": True,
                      "packaged_redaction_verified": True,
                      "packaged_pdf_redaction_verified": True,
                      "packaged_embedded_jpeg_pdf_verified": True,
                      "packaged_batch_intake_verified": True,
                      "packaged_zip_intake_verified": True,
                      "packaged_email_processing_verified": True,
                      "packaged_media_metadata_verified": True,
                      "packaged_web_page_processing_verified": True,
                      "packaged_structured_processing_verified": True,
                      "packaged_xml_yaml_processing_verified": True,
                      "packaged_source_citations_verified": True,
                      "packaged_local_citation_span_verified": True, "live_analyst_excluded": True,
                      "packaged_demo_backup_verified": True,
                      "packaged_report_pdf_verified": True,
                      "packaged_image_preview_verified": True,
                      "packaged_tiff_preview_verified": True,
                      "packaged_audio_preview_verified": True,
                      "packaged_movie_preview_verified": True,
                      "packaged_semantic_search_verified": True,
                      "packaged_ocr_status": ocr_status,
                      "packaged_jpeg_orientation_verified": args.expect_ocr,
                      "webview_loaded": True,
                      "isolated_listener_group": True, "listener_port_closed": True,
                      "listener_closed_after_abrupt_parent_exit": True,
                      "vault_verified_after_exit": True}, indent=2))


if __name__ == "__main__":
    main()
