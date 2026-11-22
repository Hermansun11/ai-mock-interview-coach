"""Offline integration of the desktop gateway and actual Streamlit settings."""

import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.desktop_app import browser_url, ready


FIRST = "offline-desktop-openai-first"
REPLACEMENT = "offline-desktop-openai-replacement"
FIRECRAWL = "offline-desktop-firecrawl"
SHORT = "offline-short-realtime-fixture"
DENIED = "offline-vault-rejects-this-value"


class PersistentFakeVault:
    """The fixture uses only synthetic values inside a disposable directory."""

    def __init__(self, path):
        self.path = path

    def _items(self):
        return json.loads(self.path.read_text()) if self.path.exists() else {}

    def get_password(self, _service, account):
        return self._items().get(account)

    def set_password(self, _service, account, key):
        if key == DENIED:
            raise OSError(key)
        self.path.write_text(json.dumps({**self._items(), account: key}))

    def delete_password(self, _service, account):
        values = self._items()
        values.pop(account, None)
        self.path.write_text(json.dumps(values))


def fixture(port: int, directory: Path):
    import uvicorn

    from coach import desktop_services, firecrawl_service, openai_service
    from coach.desktop_services import CredentialStore
    from scripts.desktop_server import make_app

    def sign(**kwargs):
        del kwargs
        (directory / "provider-invoked").touch()
        return SimpleNamespace(model_dump=lambda: {"value": SHORT, "expires_at": int(time.time()) + 120})

    def fake_client(settings):
        assert settings.api_key == REPLACEMENT
        return SimpleNamespace(realtime=SimpleNamespace(client_secrets=SimpleNamespace(create=sign)))

    openai_service._client = fake_client

    def fake_search(api_key, _payload, _timeout):
        assert api_key == FIRECRAWL
        (directory / "search-invoked").touch()
        return {"data": {"web": []}}

    firecrawl_service._post_search = fake_search
    desktop_services.sys = SimpleNamespace(platform="darwin")
    token = (directory / "launch.fixture").read_text(encoding="ascii")
    server = make_app(ROOT / "app.py", port, token, store=CredentialStore(PersistentFakeVault(directory / "fake-vault.json")))
    uvicorn.run(server, host="127.0.0.1", port=port, access_log=False, log_level="warning")


def verify(page, start, stop, directory):
    from playwright.sync_api import expect

    port, token = start()
    assert page.request.get(f"http://127.0.0.1:{port}/").status == 403
    page.goto(browser_url(port, token))
    expect(page.get_by_role("heading", name="服务设置", exact=True)).to_be_visible()
    key = page.get_by_label("OpenAI API Key")
    expect(key).to_have_attribute("type", "password")
    expect(key).to_have_attribute("autocomplete", "off")
    for value in (DENIED, FIRST):
        key.fill(value)
        page.get_by_role("button", name="保存 OpenAI Key").click()
        if value == DENIED:
            expect(page.get_by_text("无法确认保存。", exact=False)).to_be_visible()
            expect(key).to_have_count(0)
            page.get_by_role("button", name="重试读取").click()
            expect(key).to_have_value("")
        expect(page.get_by_text(value, exact=False)).to_have_count(0)
    expect(key).to_have_count(0)
    expect(page.get_by_text("已配置", exact=True)).to_have_count(1)
    assert not (directory / "provider-invoked").exists()
    assert not (directory / "search-invoked").exists()
    page.get_by_role("button", name="添加 Key").click()
    page.get_by_label("Firecrawl API Key").fill(FIRECRAWL)
    page.get_by_role("button", name="保存 Firecrawl Key").click()
    expect(page.get_by_text("已配置", exact=True)).to_have_count(2)
    page.get_by_role("button", name="替换", exact=True).first.click()
    page.get_by_label("OpenAI API Key").fill(REPLACEMENT)
    page.get_by_role("button", name="保存 OpenAI Key").click()
    expect(key).to_have_count(0)
    assert not (directory / "provider-invoked").exists()
    stop()

    next_port, token = start()
    assert next_port == port
    assert page.request.get(f"http://127.0.0.1:{port}/").status == 403
    page.goto(browser_url(port, token))
    expect(page.get_by_role("radio", name="AI 面试")).to_be_checked()
    page.get_by_label("简历文字预览（可编辑）").fill("SQL analytics and cohort investigation. " * 5)
    page.get_by_label("公司名称").fill("Example")
    page.get_by_label("准备面试的岗位").fill("Analyst")
    page.get_by_role("button", name="确认面试资料").click()
    page.get_by_role("button", name="搜索公开面经").click()
    expect(page.get_by_text("所有站点搜索完成", exact=False)).to_be_visible()
    assert (directory / "search-invoked").exists()
    page.get_by_role("button", name="跳过面经").click()
    page.get_by_role("button", name="初始化安全语音连接").click()
    expect(page.get_by_role("button", name="开始面试")).to_be_visible()
    assert (directory / "provider-invoked").exists()
    page.get_by_role("button", name="取消语音准备").click()
    expect(page.get_by_text("已取消语音准备")).to_be_visible()
    page.get_by_text("服务设置", exact=True).click()
    expect(page.get_by_text("已配置", exact=True)).to_have_count(2)
    page.get_by_role("button", name="移除", exact=True).first.click()
    page.get_by_role("button", name="确认移除", exact=True).click()
    expect(page.get_by_text("已配置", exact=True)).to_have_count(1)
    assert json.loads((directory / "fake-vault.json").read_text()) == {"firecrawl": FIRECRAWL}
    browser_data = page.evaluate("JSON.stringify({local:{...localStorage},session:{...sessionStorage}})")
    output = page.content() + browser_data + json.dumps(page.context.storage_state())
    assert not any(value in output for value in (DENIED, FIRST, REPLACEMENT, FIRECRAWL))
    print("PASS desktop first open, write failure, save, optional key, rotation, process restart, fake short-lived credential and removal")


def browser_test(app_python: str):
    from playwright.sync_api import sync_playwright

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="mockmate-desktop-browser-") as temp:
        directory = Path(temp)
        existing = None
        log = directory / "fixture.log"

        def start():
            nonlocal existing
            token = secrets.token_urlsafe(32)
            (directory / "launch.fixture").write_text(token, encoding="ascii")
            env = {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "FIRECRAWL_API_KEY")}
            with log.open("a") as handle:
                existing = subprocess.Popen(
                    [str(Path(app_python).absolute()), "-B", str(Path(__file__).resolve()), "--fixture", str(port), str(directory)],
                    cwd=directory, env=env, stdout=handle, stderr=subprocess.STDOUT,
                )
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and existing.poll() is None:
                if ready(port, token):
                    return port, token
                time.sleep(0.1)
            raise RuntimeError("Desktop fixture did not start")

        def stop():
            if existing and existing.poll() is None:
                existing.terminate()
                try:
                    existing.wait(6)
                except subprocess.TimeoutExpired:
                    existing.kill()
                    existing.wait()

        try:
            with sync_playwright() as playwright, playwright.chromium.launch() as browser:
                page = browser.new_page()
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(f"http://127.0.0.1:{port}/") else route.abort())
                verify(page, start, stop, directory)
        except Exception:
            if log.exists():
                print(log.read_text(), file=sys.stderr)
            raise
        finally:
            stop()
        assert not any(value in log.read_text() for value in (DENIED, FIRST, REPLACEMENT, FIRECRAWL))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--fixture":
        fixture(int(sys.argv[2]), Path(sys.argv[3]))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--app-python", default=sys.executable)
        browser_test(parser.parse_args().app_python)
