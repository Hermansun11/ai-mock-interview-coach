"""Keep the desktop Streamlit server private to the browser opened by MockMate."""

import hmac
import secrets
from pathlib import Path

from starlette.datastructures import Headers
from starlette.requests import HTTPConnection
from starlette.responses import HTMLResponse, PlainTextResponse, Response

from coach import desktop_services
from scripts.desktop_app import INSTANCE_PATH, OPEN_PATH, SESSION_PATH, proof


COOKIE = "mockmate_desktop"
STREAM_PATH = "/_stcore/stream"
BOOT_SCRIPT = """(async () => {
  const token = location.hash.slice(1);
  history.replaceState(null, "", location.pathname);
  if (!token) return;
  try {
    const response = await fetch("/_mockmate/session", {method:"POST", headers:{"X-MockMate-Launch":token}});
    if (response.ok) location.replace("/");
  } catch {}
})();"""


async def trace_stream(app, scope, receive, send, trace):
    async def incoming():
        message = await receive()
        if message["type"] == "websocket.receive":
            trace("socket_client_frame")
        return message

    async def outgoing(message):
        await send(message)
        if message["type"] == "websocket.accept":
            trace("socket_accepted")
        elif message["type"] == "websocket.send":
            trace("socket_server_frame")
        elif message["type"] == "websocket.close":
            trace("socket_closed_by_streamlit")

    try:
        await app(scope, incoming, outgoing)
    except Exception:
        trace("socket_server_error")
        raise


def gateway(app, port: int, token: str, *, trace=None):
    host = f"127.0.0.1:{port}"
    origin = f"http://{host}"
    session_key = secrets.token_urlsafe(32)
    script_nonce = secrets.token_urlsafe(24)

    async def serve(scope, receive, send):
        kind = scope["type"]
        if kind not in {"http", "websocket"}:
            await app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        path = scope["path"]
        stream = trace if kind == "websocket" and path == STREAM_PATH else None
        if stream:
            stream("socket_requested")
        authorization = headers.get("origin")
        valid_origin = authorization in (None, origin) and (kind != "websocket" or authorization == origin)
        response = None
        if headers.get("host") != host or not valid_origin:
            if stream:
                stream("socket_rejected_origin")
            response = PlainTextResponse("Forbidden", status_code=403)
        elif kind == "http" and path == INSTANCE_PATH and scope["method"] == "GET":
            challenge = headers.get("x-mockmate-challenge", "")
            if len(challenge) == 32 and all(ch in "0123456789abcdef" for ch in challenge):
                response = PlainTextResponse(proof(token, challenge), headers={"Cache-Control": "no-store"})
        elif kind == "http" and path == OPEN_PATH and scope["method"] == "GET":
            response = HTMLResponse(
                '<!doctype html><meta charset="utf-8"><title>MockMate</title>'
                '<p>请从 MockMate 启动器打开。 Open MockMate from its launcher.</p>'
                f'<script nonce="{script_nonce}">{BOOT_SCRIPT}</script>',
                headers={
                    "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                    "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{script_nonce}'; connect-src 'self'; frame-ancestors 'none'",
                },
            )
        elif kind == "http" and path == SESSION_PATH and scope["method"] == "POST":
            candidate = headers.get("x-mockmate-launch", "").encode("utf-8")
            if authorization == origin and hmac.compare_digest(token.encode("ascii"), candidate):
                response = Response(status_code=204, headers={"Cache-Control": "no-store"})
                response.set_cookie(COOKIE, session_key, httponly=True, samesite="strict")
            else:
                response = PlainTextResponse("Forbidden", status_code=403)
        elif hmac.compare_digest(
            session_key.encode("ascii"), HTTPConnection(scope).cookies.get(COOKIE, "").encode("utf-8"),
        ):
            if stream:
                await trace_stream(app, scope, receive, send, stream)
            else:
                await app(scope, receive, send)
            return
        elif stream:
            stream("socket_rejected_session")
        if kind == "websocket":
            await send({"type": "websocket.close", "code": 1008})
        else:
            response = response or PlainTextResponse("请从 MockMate 启动器打开。 Open MockMate from its launcher.", status_code=403)
            await response(scope, receive, send)

    return serve


def make_app(path: Path, port: int, token: str, *, store=None, trace=None):
    import streamlit as st
    from streamlit.web.bootstrap import load_config_options
    from product_ui import TOKENS

    load_config_options({
        "global.developmentMode": False,
        "server.address": "127.0.0.1", "server.port": port, "server.headless": True,
        "server.allowedHosts": ["127.0.0.1"], "server.enableCORS": True, "server.enableXsrfProtection": True,
        "server.corsAllowedOrigins": [f"http://127.0.0.1:{port}"], "server.fileWatcherType": "none",
        "server.xsrfCookieSameSite": "strict", "browser.gatherUsageStats": False,
        "client.showErrorDetails": "none", "client.toolbarMode": "minimal", "secrets.files": [],
        "theme.base": "light", "theme.primaryColor": TOKENS["accent"],
        "theme.backgroundColor": TOKENS["paper"], "theme.secondaryBackgroundColor": TOKENS["surface"],
        "theme.textColor": TOKENS["ink"],
    })
    desktop_services.activate(store)

    def safe_error(error):
        if trace:
            trace("script_import_error" if isinstance(error, ImportError) else "script_error")
        st.error("页面暂时无法加载。请从启动器重新打开。 Could not load this page. Reopen it from the launcher.")
        return True

    return gateway(st.App(path, on_script_error=safe_error), port, token, trace=trace)
