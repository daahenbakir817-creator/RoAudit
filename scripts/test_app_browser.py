"""Optional browser test of the local app. Needs Playwright, like test_browser.py."""

import argparse
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

from roaudit.app import App

HARBOR = Path("examples/Harbor").resolve()
PLACE = Path("examples/Harbor.rbxlx").resolve()


def serve(target=None):
    app = App(target)
    threading.Thread(target=app.run, daemon=True).start()
    return app


def check(browser, capture):
    app = serve()
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.set_default_timeout(8000)
    issues = []
    page.on("pageerror", lambda error: issues.append(str(error)))
    page.on("console", lambda message: issues.append(message.text) if message.type == "error" else None)
    page.on(
        "request",
        lambda request: None if request.url.startswith((app.url, "blob:")) else issues.append(request.url),
    )
    page.goto(app.url)
    if capture:
        page.screenshot(path="docs/images/app.png")
    page.click("#example")
    report = page.frame_locator("iframe")
    report.locator(".issue").first.wait_for()
    assert report.locator("#total").inner_text() == "16"
    assert not page.locator("#again").is_visible()  # The example cannot change.
    with page.expect_download() as download:
        page.click("#save")
    assert "Project report" in Path(download.value.path()).read_text("utf-8")
    page.click("#other")

    page.set_input_files("#file", PLACE)
    report.locator(".issue").first.wait_for()
    assert "Workspace" not in page.locator("#title").inner_text() and issues == [], issues
    page.click("#other")
    page.set_input_files("#folder", HARBOR)
    report.locator(".issue").first.wait_for()
    assert page.title() == "Harbor · RoAudit"
    assert page.locator("#title").inner_text().split(" · ")[0].strip() == "Harbor", page.locator("#title").inner_text()
    assert report.locator("#total").inner_text() == "16"
    page.click("#other")

    # A real drop event with a file on the page.
    page.evaluate(
        """async text => {
            const data = new DataTransfer();
            data.items.add(new File([text], "Dropped.rbxlx"));
            document.getElementById("drop").dispatchEvent(new DragEvent("drop", {dataTransfer: data, bubbles: true}));
        }""",
        PLACE.read_text("utf-8"),
    )
    report.locator(".issue").first.wait_for()
    assert page.locator("#title").inner_text() == "Dropped.rbxlx"
    page.click("#other")

    broken = Path("README.md").resolve()
    page.set_input_files("#file", broken)
    page.wait_for_selector("#problem:not([hidden])")
    assert "Choose a .rbxl" in page.locator("#reason").inner_text()
    for width in (320, 768, 1440):
        page.set_viewport_size({"width": width, "height": 800})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
    page.close()
    assert not issues, issues

    direct = serve(PLACE)
    page = browser.new_page()
    page.goto(direct.url)
    page.frame_locator("iframe").locator(".issue").first.wait_for()
    page.click("#again")
    page.frame_locator("iframe").locator(".issue").first.wait_for()
    page.close()
    print("Example, file, folder, drop, error, save and scan again OK")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--browser")
    cli.add_argument("--capture", action="store_true")
    args = cli.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.browser, headless=True)
        check(browser, args.capture)
        browser.close()
