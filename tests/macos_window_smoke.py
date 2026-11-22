"""Offline smoke test for the real WKWebView and Streamlit desktop gateway."""

from contextlib import ExitStack
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace

from AppKit import NSApplication, NSApplicationActivationPolicyRegular
from Foundation import NSDate, NSRunLoop, NSURL
from WebKit import WKMediaCaptureTypeCamera, WKMediaCaptureTypeMicrophone, WKPermissionDecisionDeny, WKPermissionDecisionPrompt

from scripts.desktop_macos import RoomWindow
from tests.desktop_package_smoke import free_port


def until(check, description):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.04))
        if check():
            return
    raise AssertionError(description)


def evaluate(web, script):
    results = []
    web.evaluateJavaScript_completionHandler_(script, lambda value, error: results.append((value, error)))
    until(lambda: results, "Embedded JavaScript did not return")
    value, error = results[0]
    assert error is None, error
    return value


def check():
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    app.finishLaunching()
    with ExitStack() as cleanup:
        folder = Path(cleanup.enter_context(TemporaryDirectory(prefix="mockmate-webkit-")))
        token = secrets.token_urlsafe(32)
        (folder / "launch.fixture").write_text(token, encoding="ascii")
        port = free_port()
        worker = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("desktop_settings_browser.py")),
             "--fixture", str(port), str(folder)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        cleanup.callback(worker.wait, 8)
        cleanup.callback(worker.terminate)
        room = RoomWindow.alloc().init()
        room.configure(port, token, worker, cleanup)
        until(lambda: room.web.URL() and room.web.URL().path() == "/", "WKWebView did not authenticate with the desktop gateway")
        until(lambda: evaluate(room.web, """Array.from(document.querySelectorAll('h1,h2,h3')).some(h => h.textContent.trim() === '服务设置')"""),
              "The real Streamlit service settings did not render in the native window")
        assert evaluate(room.web, """window.isSecureContext && typeof navigator.mediaDevices?.getUserMedia === 'function'
          && typeof AudioContext === 'function' && typeof AudioWorkletNode === 'function' && typeof WebSocket === 'function'""")
        evaluate(room.web, """void (async () => {
          const audio = new AudioContext();
          const code = 'registerProcessor("offline-check", class extends AudioWorkletProcessor { process() { return false; } });';
          const url = URL.createObjectURL(new Blob([code], {type: 'text/javascript'}));
          try {
            await audio.audioWorklet.addModule(url);
            new AudioWorkletNode(audio, 'offline-check').port.close();
            window.mockmateAudioCheck = 'ok';
          } catch (error) {
            window.mockmateAudioCheck = String(error);
          } finally {
            URL.revokeObjectURL(url);
            await audio.close();
          }
        })()""")
        until(lambda: evaluate(room.web, "window.mockmateAudioCheck || ''"), "WebKit did not complete AudioWorklet initialization")
        assert evaluate(room.web, "window.mockmateAudioCheck") == "ok"
        assert room.web.configuration().websiteDataStore().isPersistent()
        assert not room.local_url(NSURL.URLWithString_(f"https://127.0.0.1:{port}"))
        assert not room.local_url(NSURL.URLWithString_(f"http://localhost:{port}"))
        assert room.local_url(NSURL.URLWithString_(f"http://127.0.0.1:{port}"))
        decide = room.webView_requestMediaCapturePermissionForOrigin_initiatedByFrame_type_decisionHandler_
        loopback = SimpleNamespace(protocol=lambda: "http", host=lambda: "127.0.0.1", port=lambda: port)
        external = SimpleNamespace(protocol=lambda: "https", host=lambda: "example.com", port=lambda: 443)
        main = SimpleNamespace(isMainFrame=lambda: True)
        subframe = SimpleNamespace(isMainFrame=lambda: False)
        decisions = []
        for origin, frame, device in ((loopback, main, WKMediaCaptureTypeMicrophone),
                                      (external, main, WKMediaCaptureTypeMicrophone),
                                      (loopback, subframe, WKMediaCaptureTypeMicrophone),
                                      (loopback, main, WKMediaCaptureTypeCamera)):
            decide(room.web, origin, frame, device, decisions.append)
        assert decisions == [WKPermissionDecisionPrompt, WKPermissionDecisionDeny, WKPermissionDecisionDeny, WKPermissionDecisionDeny]
        room.window.close()
    print("PASS real WKWebView shows Streamlit settings, secure context, audio APIs, storage and microphone permission policy")


if __name__ == "__main__":
    check()
