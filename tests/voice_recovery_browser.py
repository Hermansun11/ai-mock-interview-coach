"""Offline browser regression using a real Streamlit page.

Run with a Python environment that has Playwright and Chromium installed:
  python tests/voice_recovery_browser.py --app-python .venv/bin/python
"""

import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from urllib.error import URLError
from urllib.request import urlopen


REPO = Path(__file__).resolve().parents[1]


def render_fixture():
    import streamlit as st

    sys.path.insert(0, str(REPO))
    import app

    original = app.realtime_voice_component
    def issue(settings, **kwargs):
        number = st.session_state.get("fixture_issues", 0) + 1
        st.session_state.fixture_issues = number
        st.session_state.fixture_voice = settings.voice
        expired = st.query_params.get("credential") == "expired" and number == 1
        return SimpleNamespace(value=f"offline-token-{number}", model="offline-model",
                               expires_at=int(time.time()) + (-2 if expired else 120))

    app.create_realtime_credential = issue
    mounted = st.sidebar.checkbox('Mount test component', value=True)
    hold_ack = st.sidebar.checkbox('Drop confirmation')
    def component(**kwargs):
        if mounted:
            if hold_ack and 'acknowledgement' in kwargs:
                kwargs['acknowledgement'] = None
            return original(**kwargs)
        return None
    app.realtime_voice_component = component
    try:
        app.main()
        st.sidebar.write(f'Saved count: {len(st.session_state.session_records)}')
        st.sidebar.write(f'Secrets voice: {st.session_state.openai_secret_voice}')
        st.sidebar.write(f'Credential voice: {st.session_state.get("fixture_voice", "")}')
        st.sidebar.write(f'Credential issues: {st.session_state.get("fixture_issues", 0)}')
        st.sidebar.write(f'Interview identifier: {st.session_state.interview_session_id}')
        widget = st.session_state.get(f"realtime_interview_{st.session_state.interview_session_id}") or {}
        result = widget.get("result") or {}
        st.sidebar.write(f'Delivery: {result.get("delivery", 0)}')
        for record in st.session_state.session_records:
            st.sidebar.write(f'Saved turns: {len(record["turns"])}')
    finally:
        app.realtime_voice_component = original


FAKE = r"""
const NativeSocket = window.WebSocket;
const sockets = [];
let failNext = false;
let replayFailure = () => {};
class OfflineRealtime {
  static OPEN = 1;
  constructor() {
    sockets.push(this); this.readyState = 1; this.bufferedAmount = 0;
    const reject = failNext; failNext = false;
    queueMicrotask(() => {
      if (reject) {
        const error = this.onerror, close = this.onclose;
        replayFailure = () => { error?.({type:'error'}); close?.({code:1006}); };
        replayFailure();
      } else this.emit('session.created');
    });
  }
  emit(type, fields = {}) { this.onmessage?.({data:JSON.stringify({type,...fields})}); }
  send() {}
  close() { this.readyState = 3; }
  drop() { this.readyState = 3; this.onclose?.(); }
}
window.WebSocket = class extends NativeSocket {
  constructor(url, protocols) {
    if (String(url).startsWith('wss://api.openai.com/')) return new OfflineRealtime();
    super(url, protocols);
  }
};
window.voiceFixture = {
  emit: (type, fields) => sockets.at(-1).emit(type, fields),
  drop: () => sockets.at(-1).drop(),
  connections: () => sockets.length,
  connected: () => sockets.at(-1)?.readyState === 1,
  failNext: () => { failNext = true; },
  replayFailure: () => replayFailure(),
  expireClock: () => {
    const current = Date.now();
    Date.now = () => current + 600000;
  },
};
const track = {enabled:false, stop() {}};
navigator.mediaDevices.getUserMedia = async () => ({getTracks:()=>[track], getAudioTracks:()=>[track]});
window.AudioContext = class {
  constructor() { this.audioWorklet = {addModule: async () => {}}; }
  async resume() {} async close() {}
  createMediaStreamSource() { return {connect() {},disconnect() {}}; }
};
window.AudioWorkletNode = class {
  port = {close() {}, postMessage: value => {
    if (value.type === 'flush') queueMicrotask(() => this.port.onmessage?.({data:{type:'flushed',captureId:value.captureId}}));
  }};
  connect() {} disconnect() {}
};
"""

def prepare(page, url, hold=False, start=True):
    from playwright.sync_api import expect

    page.goto(url)
    if hold:
        page.get_by_text('Drop confirmation',exact=True).click()
    for label, value in [('简历文字预览（可编辑）','Example skills and project work. ' * 5),('公司名称','Fixture Company'),('准备面试的岗位','Analyst')]:
        field = page.get_by_label(label, exact=True)
        field.fill(value)
        field.press('Tab')
    page.get_by_role('button',name='确认面试资料').click()
    page.get_by_role('button',name='跳过面经').click()
    page.get_by_role('button',name='初始化安全语音连接').click()
    expect(page.get_by_text('Secrets voice: sage', exact=True)).to_be_visible()
    expect(page.get_by_text('Credential voice: echo', exact=True)).to_be_visible()
    if not start:
        return
    page.get_by_role('button',name='开始面试',exact=True).click()
    expect(page.get_by_text('实时面试进行中',exact=True)).to_be_visible()
    page.evaluate("""() => {
      voiceFixture.emit('response.output_audio_transcript.done',{item_id:'q',transcript:'Test question'});
      voiceFixture.emit('input_audio_buffer.committed',{item_id:'a'});
      voiceFixture.emit('conversation.item.input_audio_transcription.completed',{item_id:'a',transcript:'Test answer'});
      voiceFixture.emit('conversation.item.input_audio_transcription.completed',{item_id:'a',transcript:'Duplicated answer'});
    }""")

def records(page):
    from playwright.sync_api import expect

    expect(page.get_by_text('Saved count: 1',exact=True)).to_be_visible(timeout=5000)
    expect(page.get_by_text('Saved turns: 2',exact=True)).to_be_visible()
    page.get_by_text('记录',exact=True).click()
    expect(page.get_by_role('heading',name='面试记录')).to_be_visible()
    expect(page.get_by_text('Test answer',exact=False)).to_be_visible()
    expect(page.get_by_text('Duplicated answer',exact=False)).to_have_count(0)

def check_browser(base_url):
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        for scenario in ('disconnect', 'remount', 'ack-retry', 'cancel-setup'):
            page = browser.new_page(accept_downloads=True)
            page.set_default_timeout(8000)
            page.add_init_script(FAKE)
            page.route('**/*',lambda route: route.continue_() if route.request.url.startswith(base_url + '/') else route.abort())
            prepare(page, base_url, hold=scenario == 'ack-retry', start=scenario != 'cancel-setup')
            if scenario == 'cancel-setup':
                page.get_by_role('button', name='取消语音准备').click()
                expect(page.get_by_text('已取消语音准备', exact=True)).to_be_visible()
                expect(page.get_by_text('Saved count: 0', exact=True)).to_be_visible()
                expect(page.get_by_role('radio', name='记录')).to_be_enabled()
                assert page.evaluate('voiceFixture.connections()') == 0
                print('PASS cancel-setup: no interview record or voice connection', flush=True)
                page.close()
                continue
            if scenario == 'remount':
                page.get_by_text('Mount test component',exact=True).click()
                expect(page.get_by_role('button',name='开始面试',exact=True)).to_have_count(0)
                page.get_by_text('Mount test component',exact=True).click()
            else:
                page.evaluate('voiceFixture.drop()')
            if scenario == 'ack-retry':
                expect(page.get_by_text('Saved count: 1',exact=True)).to_be_visible()
                with page.expect_download() as download:
                    page.get_by_role('button',name='下载本地转写').click()
                assert 'Test answer' in download.value.path().read_text()
                expect(page.get_by_text('Delivery: 1',exact=True)).to_be_visible()
                page.get_by_role('button',name='重投转写').click()
                expect(page.get_by_text('Delivery: 2',exact=True)).to_be_visible()
                expect(page.get_by_text('Saved count: 1',exact=True)).to_be_visible()
                page.get_by_text('Drop confirmation',exact=True).click()
            expect(page.get_by_text('转写已保存',exact=True)).to_be_visible()
            expect(page.locator('.caption.candidate')).to_have_count(1)
            records(page)
            assert page.evaluate('voiceFixture.connections()') == 1
            print(f'PASS {scenario}: one record, two turns, no new voice connection',flush=True)
            page.close()
        for reason in ("expired", "handshake", "active-expiry"):
            page = browser.new_page()
            page.set_default_timeout(8000)
            page.add_init_script(FAKE)
            page.route('**/*', lambda route: route.continue_() if route.request.url.startswith(base_url + '/') else route.abort())
            prepare(page, f"{base_url}/?credential={reason}", start=reason == "active-expiry")
            identifier = page.get_by_text("Interview identifier:", exact=False)
            original_interview = identifier.inner_text()
            if reason == "active-expiry":
                page.evaluate("voiceFixture.expireClock()")
                page.get_by_text("Drop confirmation", exact=True).click()
                expect(page.get_by_text("Credential issues: 1", exact=True)).to_be_visible()
                assert page.evaluate("voiceFixture.connected()")
                assert page.evaluate("voiceFixture.connections()") == 1
                expect(page.get_by_role("button", name="换发语音凭据")).to_have_count(0)
                page.get_by_text("Drop confirmation", exact=True).click()
                page.evaluate("voiceFixture.drop()")
                records(page)
                page.get_by_text("AI 面试", exact=True).click()
                page.get_by_role("button", name="使用相同资料再面试").click()
                expect(identifier).not_to_have_text(original_interview)
                expect(page.get_by_text("Saved count: 1", exact=True)).to_be_visible()
                expect(page.get_by_text("Fixture Company", exact=True)).to_be_visible()
            else:
                if reason == "handshake":
                    page.evaluate("voiceFixture.failNext()")
                page.get_by_role("button", name="开始面试", exact=True).click()
                renew = page.get_by_role("button", name="换发语音凭据")
                expect(renew).to_be_visible()
                expect(page.get_by_text("Credential issues: 1", exact=True)).to_be_visible()
                assert page.evaluate("voiceFixture.connections()") == (0 if reason == "expired" else 1)
                renew.click()
                expect(page.get_by_text("Credential issues: 2", exact=True)).to_be_visible()
                expect(identifier).to_have_text(original_interview)
                page.get_by_role("button", name="开始面试", exact=True).click()
                expect(page.get_by_text("实时面试进行中", exact=True)).to_be_visible()
                if reason == "handshake":
                    page.evaluate("voiceFixture.replayFailure()")
                    assert page.evaluate("voiceFixture.connected()")
                expect(renew).to_have_count(0)
                expect(page.get_by_text("Saved count: 0", exact=True)).to_be_visible()
                assert page.evaluate("voiceFixture.connections()") == (1 if reason == "expired" else 2)
            print(f"PASS credential {reason}", flush=True)
            page.close()
        browser.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-python", type=Path, default=Path(sys.executable))
    args = parser.parse_args()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    base_url = f"http://127.0.0.1:{port}"
    env = {name: value for name, value in os.environ.items() if not name.startswith(("OPENAI_", "FIRECRAWL_"))}
    env["PYTHONPATH"] = str(REPO)
    env["OPENAI_REALTIME_VOICE"] = "echo"
    with TemporaryDirectory(prefix="mockmate-voice-test-") as temp:
        secrets = Path(temp) / "fixture-secrets.toml"
        secrets.write_text('OPENAI_REALTIME_VOICE = "sage"\n', encoding="utf-8")
        log = Path(temp) / "streamlit.log"
        with log.open("w") as output, subprocess.Popen(
            [str(args.app_python.absolute()), "-B", "-c",
             "from pathlib import Path; from scripts.run_app import launch; import sys; launch(Path(sys.argv[1]), sys.argv[2:])",
             str(Path(__file__).resolve()),
             "--server.address", "127.0.0.1", "--server.port", str(port), "--server.headless", "true",
             "--browser.gatherUsageStats", "false", "--secrets.files", str(secrets), "--", "--fixture"],
            cwd=temp, env=env, stdout=output, stderr=subprocess.STDOUT,
        ) as server:
            try:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline and server.poll() is None:
                    try:
                        with urlopen(base_url + "/_stcore/health", timeout=0.5) as response:
                            if response.read() == b"ok":
                                break
                    except (URLError, TimeoutError):
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Streamlit fixture failed to start")
                check_browser(base_url)
            except Exception:
                print(log.read_text(), file=sys.stderr)
                raise
            finally:
                if server.poll() is None:
                    server.terminate()
                    try:
                        server.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        server.kill()


if __name__ == "__main__":
    if sys.argv[1:] == ["--fixture"]:
        render_fixture()
    else:
        main()
