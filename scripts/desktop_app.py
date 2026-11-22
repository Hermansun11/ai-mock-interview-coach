"""Start the private local server and the platform's MockMate window."""

import argparse
from contextlib import contextmanager
import hashlib
import hmac
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener
import webbrowser


DEFAULT_PORT = 8503
ROOT = Path(getattr(sys, "_MEIPASS", str(Path(__file__).resolve().parents[1])))
OPEN_PATH = "/_mockmate/open"
SESSION_PATH = "/_mockmate/session"
INSTANCE_PATH = "/_mockmate/instance"


def proof(token: str, challenge: str) -> str:
    return hmac.new(token.encode("ascii"), challenge.encode("ascii"), hashlib.sha256).hexdigest()


def session_path(directory: Path, port: int) -> Path:
    return directory / f"launch-{port}.session"


def runtime_directory() -> Path:
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "MockMate" / "run"
    return Path.home() / "Library" / "Application Support" / "MockMate" / "run"


def lock_instance(file) -> bool:
    if sys.platform == "win32":
        import msvcrt
        file.seek(0)
        try:
            # A byte beyond EOF can be locked, even when the file is empty.
            # Reading this byte before locking would fail on a second launch.
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
    else:
        import fcntl
        try:
            fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
    return True


def browser_url(port: int, token: str) -> str:
    return f"http://127.0.0.1:{port}{OPEN_PATH}#{token}"


def ready(port: int, token: str) -> bool:
    challenge = secrets.token_hex(16)
    request = Request(
        f"http://127.0.0.1:{port}{INSTANCE_PATH}",
        headers={"X-MockMate-Challenge": challenge},
    )
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=0.25) as response:
            result = response.read(65)
        return hmac.compare_digest(result, proof(token, challenge).encode("ascii"))
    except (OSError, ValueError):
        return False


def run_server(port: int, directory: Path, *, startup_trace: bool = False) -> None:
    import threading

    import uvicorn
    from scripts.desktop_server import make_app

    token = session_path(directory, port).read_text(encoding="ascii")
    reported: set[str] = set()

    def trace(stage: str) -> None:
        if stage not in reported:
            reported.add(stage)
            print(f"mockmate-startup:{stage}", file=sys.stderr, flush=True)

    app = make_app(ROOT / "app.py", port, token, trace=trace if startup_trace else None)
    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=port, access_log=False, log_config=None, log_level="critical",
        # Like Streamlit's own server, use uncompressed frames on the loopback connection.
        ws_per_message_deflate=False,
    ))

    def wait_for_launcher_exit() -> None:
        if sys.stdin is not None:
            sys.stdin.buffer.read(1)
        else:
            # Windowed builds can have no standard streams. The launcher's lock
            # also disappears on a crash, so the worker won't be left running.
            with (directory / f"instance-{port}.lock").open("a+b", buffering=0) as lock:
                while session_path(directory, port).is_file() and not lock_instance(lock):
                    time.sleep(0.25)
        server.should_exit = True

    threading.Thread(target=wait_for_launcher_exit, daemon=True).start()
    server.run()


def start_worker(port: int, directory: Path, *, startup_trace: bool = False) -> subprocess.Popen:
    command = [sys.executable]
    if not getattr(sys, "frozen", False):
        command += [str(Path(__file__).resolve())]
    command += ["--serve", str(directory), "--port", str(port)]
    if startup_trace:
        command.append("--startup-trace")
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("OPENAI_API_KEY", "FIRECRAWL_API_KEY")}
    return subprocess.Popen(
        command, cwd=directory, env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=None if startup_trace else subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def stop_worker(worker: subprocess.Popen) -> None:
    if worker.stdin:
        worker.stdin.close()
    try:
        worker.wait(timeout=5)
    except subprocess.TimeoutExpired:
        worker.terminate()
        try:
            worker.wait(timeout=2)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait()


def port_is_free(port: int) -> bool:
    with socket.socket() as probe:
        try:
            if sys.platform != "win32":
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


@contextmanager
def serve_for_launcher(port: int, directory: Path, *, startup_trace: bool = False):
    # The caller must hold the instance lock until the worker has stopped.
    token_file = session_path(directory, port)
    token = secrets.token_urlsafe(32)
    token_file.unlink(missing_ok=True)
    fd = os.open(token_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    worker = None
    try:
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(token)
        worker = start_worker(port, directory, startup_trace=startup_trace)
        yield token, worker
    finally:
        token_file.unlink(missing_ok=True)
        if worker is not None:
            stop_worker(worker)


def show_browser_launcher(port: int) -> None:
    import tkinter as tk
    from tkinter import messagebox, ttk

    root = tk.Tk()
    root.withdraw()
    root.title("MockMate")
    root.geometry("420x182")
    root.resizable(False, False)
    directory = runtime_directory()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    token_file = session_path(directory, port)
    with (directory / f"instance-{port}.lock").open("a+b", buffering=0) as lock:
        if not lock_instance(lock):
            for _ in range(60):
                try:
                    token = token_file.read_text(encoding="ascii")
                except OSError:
                    token = ""
                if token and ready(port, token):
                    if not webbrowser.open(browser_url(port, token)):
                        messagebox.showerror("MockMate", "默认浏览器无法打开。请检查系统的默认浏览器设置。", parent=root)
                    root.destroy()
                    return
                time.sleep(0.25)
            messagebox.showerror("MockMate", "已有 MockMate 实例正在启动或未响应。请退出它后重试。", parent=root)
            root.destroy()
            return
        if not port_is_free(port):
            messagebox.showerror("MockMate", f"本机端口 {port} 已被占用。关闭占用该端口的应用后重试。", parent=root)
            root.destroy()
            return
        frame = ttk.Frame(root, padding=20)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="MockMate", font=("TkDefaultFont", 18, "bold")).pack(anchor="w")
        status = tk.StringVar(value="正在启动 MockMate…")
        ttk.Label(frame, textvariable=status, wraplength=374).pack(anchor="w", pady=(10, 12))

        def open_browser() -> None:
            if ready(port, token):
                if webbrowser.open(browser_url(port, token)):
                    status.set("MockMate 已就绪。关闭浏览器后可从这里重新打开。")
                else:
                    status.set("默认浏览器无法打开。检查系统设置后点击「打开 MockMate」。")

        buttons = ttk.Frame(frame)
        buttons.pack(anchor="w")
        open_button = ttk.Button(buttons, text="打开 MockMate", command=open_browser, state="disabled")
        open_button.pack(side="left")
        ttk.Button(buttons, text="退出", command=root.destroy).pack(side="left", padx=(10, 0))
        root.deiconify()

        try:
            with serve_for_launcher(port, directory) as (token, worker):
                started = time.monotonic()

                def poll() -> None:
                    if worker.poll() is not None or time.monotonic() - started > 25:
                        status.set("无法启动 MockMate。请退出后重试。")
                    elif ready(port, token):
                        open_button.configure(state="normal")
                        open_browser()
                    else:
                        root.after(200, poll)

                root.after(20, poll)
                root.mainloop()
        except OSError:
            messagebox.showerror("MockMate", "无法启动本地服务。请检查安装或重新打开。", parent=root)
            root.destroy()


def main() -> None:
    cli = argparse.ArgumentParser()
    cli.add_argument("--port", type=int, default=DEFAULT_PORT, choices=range(1024, 65536), metavar="PORT")
    cli.add_argument("--serve", type=Path, help=argparse.SUPPRESS)
    cli.add_argument("--startup-trace", action="store_true", help=argparse.SUPPRESS)
    args = cli.parse_args()
    if args.serve is not None:
        run_server(args.port, args.serve, startup_trace=args.startup_trace)
    elif sys.platform == "darwin":
        from scripts.desktop_macos import show_window

        show_window(args.port)
    else:
        show_browser_launcher(args.port)


if __name__ == "__main__":
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    main()
