"""Native offline checks for a built or installed MockMate executable."""

import argparse
from http.cookiejar import CookieJar
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

from coach.desktop_services import CredentialStore
from scripts.desktop_app import (
    SESSION_PATH, lock_instance, ready, runtime_directory, session_path,
)


def native_vault_check() -> None:
    store = CredentialStore(service="com.mockmate.desktop.offline-check." + secrets.token_hex(12))
    try:
        store.save("openai", "offline-fixture-first")
        store.save("firecrawl", "offline-fixture-optional")
        assert store.read("openai") == "offline-fixture-first"
        store.save("openai", "offline-fixture-replacement")
        assert store.read("openai") == "offline-fixture-replacement"
        store.remove("openai")
        assert store.read("openai") is None
        assert store.read("firecrawl") == "offline-fixture-optional"
    finally:
        store.remove("openai")
        store.remove("firecrawl")
    print("PASS native credential storage, rotation and cleanup")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def wait_for_worker(process, marker: Path, port: int) -> str:
    deadline = time.monotonic() + 25
    while process.poll() is None and time.monotonic() < deadline:
        if marker.exists():
            token = marker.read_text(encoding="ascii")
            if token and ready(port, token):
                return token
        time.sleep(0.1)
    raise RuntimeError("The packaged worker did not become ready.")


def authenticate(port: int, token: str) -> None:
    origin = f"http://127.0.0.1:{port}"
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
    try:
        client.open(origin, timeout=3)
    except HTTPError as exc:
        assert exc.code == 403
    else:
        raise AssertionError("Desktop server accepted a browser without a launch session.")
    request = Request(origin + SESSION_PATH, method="POST", headers={"Origin": origin, "X-MockMate-Launch": token})
    with client.open(request, timeout=3) as response:
        assert response.status == 204
    with client.open(origin + "/_stcore/health", timeout=3) as response:
        assert response.read() == b"ok"


def packaged_worker_check(executable: Path) -> None:
    port = free_port()
    with TemporaryDirectory(prefix="mockmate-package-smoke-") as folder:
        directory = Path(folder)
        marker = session_path(directory, port)
        fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(secrets.token_urlsafe(32))
        with (directory / f"instance-{port}.lock").open("a+b", buffering=0) as lock:
            assert lock_instance(lock)
            process = subprocess.Popen(
                [str(executable), "--serve", str(directory), "--port", str(port)],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            try:
                token = wait_for_worker(process, marker, port)
                authenticate(port, token)
            finally:
                marker.unlink(missing_ok=True)
                process.stdin.close()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                    raise
            assert process.returncode == 0
    print("PASS packaged local server authentication and shutdown")


def launcher_check(executable: Path) -> None:
    port = free_port()
    marker = session_path(runtime_directory(), port)
    command = [str(executable), "--port", str(port)]
    launcher = subprocess.Popen(command)
    duplicate = None
    try:
        token = wait_for_worker(launcher, marker, port)
        duplicate = subprocess.Popen(command)
        assert duplicate.wait(timeout=20) == 0
        assert launcher.poll() is None and marker.read_text(encoding="ascii") == token and ready(port, token)
        authenticate(port, token)
        if sys.platform == "darwin":
            from AppKit import NSRunningApplication

            app = NSRunningApplication.runningApplicationWithProcessIdentifier_(launcher.pid)
            assert app is not None and app.bundleIdentifier() == "com.mockmate.desktop"
            assert app.terminate()
            assert launcher.wait(timeout=12) == 0
            assert not marker.exists()
    finally:
        if duplicate is not None and duplicate.poll() is None:
            duplicate.terminate()
            duplicate.wait(timeout=5)
        marker.unlink(missing_ok=True)
        if launcher.poll() is None:
            launcher.terminate()
            launcher.wait(timeout=5)
    deadline = time.monotonic() + 8
    while ready(port, token) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not ready(port, token)
    print("PASS windowed launcher opens its worker and a second launch reuses it")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="Installed or bundled MockMate.exe, or MockMate.app")
    parser.add_argument("--launcher", action="store_true", help="Exercise the native window, or the browser launcher on Windows")
    args = parser.parse_args()
    executable = args.package.resolve()
    if executable.suffix == ".app":
        executable = executable / "Contents" / "MacOS" / "MockMate"
    if not executable.is_file():
        parser.error("The packaged executable was not found.")
    native_vault_check()
    packaged_worker_check(executable)
    if args.launcher:
        launcher_check(executable)


if __name__ == "__main__":
    main()
