"""Capture the real Streamlit UI with synthetic services, never live credentials.

Install requirements-dev.txt and run `python -m playwright install chromium`, then:
  python -m scripts.capture_showcase
Add --hold-seconds 12 to leave each section readable in a roughly one-minute silent recording.
"""

import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]


def main():
    from playwright.sync_api import sync_playwright
    from tests.product_ui_browser import check_product_views
    from tests.voice_recovery_browser import FAKE

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/media")
    parser.add_argument("--hold-seconds", type=float, default=0)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    base_url = f"http://127.0.0.1:{port}"
    env = {key: value for key, value in os.environ.items() if not key.startswith(("OPENAI_", "FIRECRAWL_"))}
    env.update(PYTHONPATH=str(ROOT), PYTHONUTF8="1", OPENAI_API_KEY="offline-openai", FIRECRAWL_API_KEY="offline-firecrawl")

    def capture(page, section, language):
        from playwright.sync_api import expect

        if section == "report":
            expect(page.get_by_text("Review saved to this browser", exact=True)).to_be_visible()
        page.get_by_test_id("stMain").evaluate("element => element.scrollTop = 0")
        if args.hold_seconds > 0:
            page.wait_for_timeout(args.hold_seconds * 1000)
        page.screenshot(path=output / f"{section}.png", animations="disabled")
        if section == "report":
            page.get_by_role("heading", name="Question-by-question review").scroll_into_view_if_needed()
            page.screenshot(path=output / "evidence.png", animations="disabled")
            if args.hold_seconds > 0:
                page.wait_for_timeout(args.hold_seconds * 1000)

    with TemporaryDirectory(prefix="mockmate-showcase-") as temp:
        temp = Path(temp)
        secrets = temp / "empty.toml"
        secrets.write_text("", encoding="utf-8")
        log = temp / "server.log"
        with log.open("w", encoding="utf-8") as stream, subprocess.Popen(
            [sys.executable, "-B", "-c",
             "from pathlib import Path; from scripts.run_app import launch; import sys; launch(Path(sys.argv[1]), sys.argv[2:])",
             str(ROOT / "tests/voice_recovery_browser.py"),
             "--server.address", "127.0.0.1", "--server.port", str(port),
             "--server.headless", "true", "--server.fileWatcherType", "none",
             "--browser.gatherUsageStats", "false", "--client.toolbarMode", "minimal",
             "--secrets.files", str(secrets), "--", "--fixture"],
            cwd=temp, env=env, stdout=stream, stderr=subprocess.STDOUT,
        ) as server:
            try:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline and server.poll() is None:
                    try:
                        with urlopen(base_url + "/_stcore/health", timeout=1) as response:
                            if response.read() == b"ok":
                                break
                    except (URLError, TimeoutError):
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Showcase server did not start")
                with sync_playwright() as p:
                    browser = p.chromium.launch(slow_mo=100)
                    check_product_views(browser, base_url, FAKE, None,
                                        variants=(("en", "desktop", (1440, 1000)),),
                                        capture_hook=capture, video_dir=output / "recording")
                    browser.close()
            except Exception:
                print(log.read_text(encoding="utf-8", errors="replace"), file=sys.stderr)
                raise
            finally:
                if os.name == "nt":
                    # The Windows venv launcher owns a child Python process.
                    # Stop only the process tree created above before temp cleanup.
                    subprocess.run(["taskkill", "/PID", str(server.pid), "/T", "/F"],
                                   capture_output=True, check=False)
                else:
                    server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
    print(f"Captured synthetic-service walkthrough to {output}")


if __name__ == "__main__":
    main()
