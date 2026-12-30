"""Optional browser integration checks against the loopback server."""

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from flowroom.cli import simulate

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.set_default_timeout(4000)
    page.goto("http://127.0.0.1:8820/")

    def click(s):
        page.get_by_role("button", name=s, exact=True).click()

    page.locator("#paper button.hot").wait_for()
    assert page.locator("#paper button").count() == 10
    page.locator("#workbench summary").click()
    page.locator("#needed").fill("routine")
    click("Verify")
    page.locator("#issues").get_by_text("proven", exact=False).first.wait_for()
    with page.expect_download() as exported:
        click("Export tests")
    code = exported.value.path().read_text()
    assert "def test_" in code
    compile(code, "test_workflow.py", "exec")
    click("Analyze")
    page.locator("#issues").get_by_text("FR205", exact=False).first.wait_for()
    page.locator("#issues button").first.click()
    page.locator("#status").filter(has_text="completed").wait_for()
    click("Visit counts")
    assert "frames" in page.locator("#paper button").first.inner_text()
    page.locator("#paper button[data-key='panel']").click(modifiers=["Shift"])
    click("Copy fragment")
    click("Paste into JSON")
    assert "copy_panel" in json.loads(page.locator("#source").input_value())["flow"]["nodes"]
    page.reload()
    page.locator("#paper button.hot").wait_for()
    click("Pin version")
    click("Step")
    assert "Revision 1" in page.locator("#counter").inner_text()
    click("Light / dark")
    click("Light / dark")
    node = page.locator("#paper button[data-key=panel]")
    before = node.bounding_box()["x"]
    node.press("Alt+ArrowRight")
    assert node.bounding_box()["x"] > before
    click("Auto layout")
    with page.expect_download() as svg:
        click("Export SVG")
    assert "panel" in svg.value.path().read_text()
    with page.expect_download() as xml:
        click("Export BPMN")
    page.locator("#import").set_input_files(xml.value.path())
    page.locator("#undo:enabled").wait_for()
    page.locator("#paper button[data-key=panel]").click()
    page.locator("#node").fill(
        '{"kind":"task","seats":["safety","quality","audit"],"need":3,"then":"sign","timeout":86400,"expired":"escalate"}'
    )
    click("Apply and restart")
    page.locator("#paper button.hot").filter(has_text="3 of 3").wait_for()
    click("Compare versions")
    page.locator("#versions article").first.wait_for()
    assert page.locator("#versions article").first.locator("pre").count() == 2
    page.locator("#review").filter(has_text="panel").wait_for()
    click("Undo edit")
    page.locator("#paper button.hot").filter(has_text="2 of 3").wait_for()
    click("Redo edit")
    page.locator("#paper button.hot").filter(has_text="3 of 3").wait_for()
    click("Undo edit")
    page.locator("#paper button.hot").filter(has_text="2 of 3").wait_for()
    click("Vote · safety")
    page.locator("#status").filter(has_text="revision 2").wait_for()
    click("Vote · quality")
    click("Vote · manager")
    click("Claim · reserve")
    click("ack · reserve")
    click("confirmed · true")
    page.locator("#status").filter(has_text="completed").wait_for()
    with page.expect_download() as download:
        click("Export scenario")
    assert simulate(json.loads(download.value.path().read_text()))[-1]["status"] == "completed"
    page.locator("#domain").select_option("procurement")
    page.get_by_role("button", name="Vote · director").wait_for()
    page.screenshot(path="studio.png", full_page=True)
    click("Advance to 86400 s")
    click("Vote · supervisor")
    page.get_by_role("button", name="Vote · compliance").wait_for()
    page.locator("#node").fill('{"kind":"delay","seconds":1,"then":"unknown"}')
    click("Apply and restart")
    page.locator("#error").filter(has_text="Unknown target").wait_for()
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= 390")
    page.goto(Path("flowroom-handbook.html").resolve().as_uri())
    page.get_by_label("Search").fill("compensation")
    assert page.locator("section:visible").count()
    page.locator("nav a").first.click()
    assert page.locator("#search").input_value() == ""
    assert page.evaluate("document.documentElement.scrollWidth <= 390")
    browser.close()
    print("Browser checks passed")
