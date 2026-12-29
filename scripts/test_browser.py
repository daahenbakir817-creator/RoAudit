"""Optional browser integration suite. Run from a checkout with Playwright installed."""

import argparse
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from roaudit.engine import scan
from roaudit.exports import render


def test_browser(browser, capture):
    root = Path("examples/Harbor")
    data = scan(root, project=root / "default.project.json")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        html = tmp / "test.html"
        html.write_text(render(data, "html"), "utf-8")
        page = browser.new_page(offline=True)
        page.set_default_timeout(5000)
        issues = []
        page.on("pageerror", lambda exc: issues.append(str(exc)))
        page.on("request", lambda req: issues.append(req.url) if not req.url.startswith("file:") else None)
        page.on("console", lambda msg: issues.append(msg.text) if msg.type == "error" else None)
        for width, height in [(1440, 960), (1024, 850), (768, 940), (390, 844), (320, 760)]:
            page.set_viewport_size(dict(width=width, height=height))
            page.goto(html.as_uri())
            assert page.locator(".issue").count() == 15, issues
            if capture and width in (1440, 390):
                page.screenshot(path=f"docs/images/report-{width}.png")
            page.click("#quick")
            assert page.locator(".issue").count() == 3
            page.click("#reset")
            page.select_option("#severity", "info")
            assert page.locator(".issue").count() == 3
            page.click("#reset")
            page.fill("#search", "RA201")
            assert page.locator(".issue").count() == 1
            page.click("#theme")
            page.locator("summary.grid").press("Enter")
            page.wait_for_selector(".guidance")
            if capture and width == 1440:
                page.screenshot(path="docs/images/guidance.png", full_page=True)
            for view in ("findings", "files", "dependencies"):
                if view != "findings":
                    page.click("#view-" + view)
                if view == "files":
                    page.select_option("#order", "lines")
                    assert page.locator(".file").count() == 10
                if view == "dependencies":
                    page.locator(".module summary").first.click()
                    page.wait_for_selector(".targets li")
                assert page.evaluate("document.body.scrollWidth <= innerWidth"), (width, view)
            print(f"{width} x {height} OK")
        baseline = tmp / "baseline.json"
        baseline.write_text(render(data, "json"), "utf-8")
        comparison = scan(root, project=root / "default.project.json", baseline=baseline)
        html.write_text(render(comparison, "html"), "utf-8")
        page.goto(html.as_uri())
        page.click("#delta .unchanged")
        assert page.locator(".issue").count() == 15
        page.click("#delta .new")
        assert page.locator(".issue").count() == 0
        data["files"][0]["path"] = "</script><img src=x>"
        data["findings"] = [{**f, "path": f"{i}/{f['path']}"} for i in range(4) for f in data["findings"]]
        html.write_text(render(data, "html"), "utf-8")
        page.goto(html.as_uri())
        assert not page.locator("img").count()
        page.get_by_text("Next", exact=True).click()
        assert page.locator(".issue").count() == 20
        site = Path("docs/index.html").resolve()
        for width in (320, 768, 1440):
            page.set_viewport_size(dict(width=width, height=920))
            page.goto(site.as_uri())
            assert page.evaluate("document.body.scrollWidth <= innerWidth"), ("site", width)
            assert page.evaluate("Array.from(document.images).every(i => i.naturalWidth > 0)"), issues
            page.click("a[href='example/comparison.html']")
            assert page.locator("#delta .new").inner_text().strip() == "1 new"
            page.click("#delta .resolved")
            assert page.locator(".issue").count() == 1
        assert not issues, issues
        print("Comparison, pagination, HTML isolation and offline checks OK")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--browser", help="Path to a local Chromium executable")
    cli.add_argument("--capture", action="store_true", help="Refresh documentation screenshots")
    args = cli.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.browser, headless=True)
        print("Chromium", browser.version)
        test_browser(browser, args.capture)
        browser.close()
