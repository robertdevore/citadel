"""Use Citadel's isolated synthetic workstation harness to capture the released UI."""
import json, os, sys, subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
from workstation import WorkstationTests, CHROME, REPO

case = WorkstationTests()
try:
    case.setUp()
    env = dict(os.environ, CITADEL_HOME=case.tmp.name)
    demo = json.loads(subprocess.check_output([REPO / "citadel", "--json", "demo"], env=env))["result"]
    subprocess.check_call([REPO / "citadel", "offline", "on"], env=env, stdout=subprocess.DEVNULL)
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=str(CHROME), headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900},device_scale_factor=2)
        case.open_workstation(page)
        page.locator("#vault").select_option(demo["vaults"][0])
        page.locator("#unlock").get_by_label("Passphrase",exact=True).fill(demo["demo_passphrase"])
        page.get_by_role("button",name="Unlock vault").click()
        page.locator("#compartment").select_option(demo["tour"]["lab"])
        def view(name):
            page.locator(f'nav button[data-view="{name}"]').click()
            page.wait_for_timeout(2600)
        def shot(name):
            page.mouse.move(1,1)
            page.wait_for_timeout(1000)
            page.screenshot(path=HERE/"screens"/(name+".png"))
            print(name, page.locator("#results").inner_text()[:90], flush=True)
        page.locator("#results").get_by_text("Workspace layout").first.wait_for()
        shot("overview")
        view("board")
        page.get_by_label("Saved boards",exact=True).select_option(demo["tour"]["board"])
        page.get_by_role("button",name="Move Calibration plate",exact=True).wait_for()
        page.locator(".board-canvas").screenshot(path=HERE/"screens/links.png")
        for section, title, filename in [("documents", "Reference readings by station", "table"),
                                         ("missions", "Reconcile conflicting readings", "tasks"),
                                         ("dossiers", "Meridian daily intelligence · synthetic", "report")]:
            view(section)
            page.locator("#results").get_by_text(title, exact=True).first.click(timeout=15000)
            page.wait_for_timeout(3300)
            shot(filename)
        view("search")
        page.locator("#query").fill("42 units")
        page.locator("#query").press("Enter")
        page.wait_for_timeout(3000)
        shot("search")
        page.get_by_role("button",name="Calibration log · synthetic",exact=True).first.click(timeout=5000)
        page.wait_for_timeout(2500)
        shot("log")
        browser.close()
finally:
    case.doCleanups()
