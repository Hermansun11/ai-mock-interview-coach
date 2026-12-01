"""Exercise the public static walkthrough locally with all remote requests blocked."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread


ROOT = Path(__file__).resolve().parents[1]


def main():
    from playwright.sync_api import expect, sync_playwright

    screenshots = ROOT / "artifacts/showcase"
    screenshots.mkdir(parents=True, exist_ok=True)
    handler = partial(SimpleHTTPRequestHandler, directory=str(ROOT / "docs"))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        base_url = f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                for width in (1440, 390):
                    context = browser.new_context(viewport={"width": width, "height": 1000},
                                                  reduced_motion="reduce")
                    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base_url + "/") else route.abort())
                    page = context.new_page()
                    page.goto(base_url + "/demo/")
                    expect(page.get_by_role("heading", name="Practice your story. See what supports it.")).to_be_visible()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
                    page.get_by_role("tab", name="02 Interview").click()
                    expect(page.get_by_role("heading", name="Keep the conversation in view.")).to_be_visible()
                    page.get_by_role("tab", name="02 Interview").press("ArrowRight")
                    expect(page.get_by_role("tab", name="03 Review")).to_have_attribute("aria-selected", "true")
                    page.get_by_role("tab", name="03 Review").press("Home")
                    expect(page.get_by_role("tab", name="01 Prepare")).to_have_attribute("aria-selected", "true")
                    for tab in ("01 Prepare", "02 Interview", "03 Review"):
                        page.get_by_role("tab", name=tab).click()
                        image = page.locator('[role="tabpanel"]:not([hidden]) img')
                        expect(image).to_be_visible()
                        image.evaluate("image => image.decode()")
                        assert image.evaluate("image => image.naturalWidth") == 1440
                    page.get_by_role("button", name="Specificity", exact=True).click()
                    expect(page.locator("#answer mark")).to_have_text("I automated the merge with SQL and saved two hours a week.")
                    expect(page.locator("#suggestion")).to_have_text("Explain how you measured the time savings.")
                    with page.expect_download() as report:
                        page.get_by_role("link", name="Download the full sample report").click()
                    assert "No model call was made" in report.value.path().read_text(encoding="utf-8")
                    page.locator("video").evaluate("video => video.load()")
                    page.wait_for_function("document.querySelector('video').readyState >= 1")
                    duration = page.locator("video").evaluate("video => video.duration")
                    assert 60 <= duration <= 90, duration
                    page.evaluate("window.scrollTo(0,0)")
                    page.screenshot(path=screenshots / f"demo-{width}.png", full_page=True)
                    context.close()
                    print(f"PASS static demo at {width}px: layout, tabs, keyboard, evidence, image decode, download, {duration:.1f}s video")
                browser.close()
        finally:
            server.shutdown()
            worker.join(timeout=5)


if __name__ == "__main__":
    main()
