# -*- coding: utf-8 -*-
"""ASGI bridge gateway for paired mobile devices.

The gateway is the only listener reachable from the network:

* ``/m/*``   – public pairing endpoints protected by one-shot QR codes
               (plus a PIN on public tunnels);
* everything else – requires a mobile device token, then streams the
  request to the loopback-only QwenPaw backend.

The main backend never gains a second, network-facing listener.
"""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request, WebSocket, status
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.background import BackgroundTask

from ..app.auth import verify_token
from .store import MobileStore, PairingExchangeError

_BRIDGE_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>QwenPaw Mobile</title>
<style>
:root{font-family:system-ui,-apple-system,"Segoe UI",sans-serif}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#f5f5f7;color:#111}
@media(prefers-color-scheme:dark){body{background:#111315;color:#f5f5f7}.card{background:#1b1c1f!important;color:#f5f5f7!important}}
.card{width:min(92vw,360px);padding:28px;border-radius:18px;background:#fff;box-shadow:0 12px 40px rgba(0,0,0,.12);box-sizing:border-box;text-align:center}
h1{font-size:20px;margin:0 0 8px}
p{font-size:14px;color:inherit;opacity:.72;line-height:1.5;margin:8px 0}
input{width:100%;box-sizing:border-box;padding:12px;font-size:22px;letter-spacing:8px;text-align:center;border:1px solid #c9c9cf;border-radius:10px;margin-top:18px;background:transparent;color:inherit}
button{width:100%;margin-top:14px;padding:12px;font-size:15px;border:0;border-radius:10px;background:#2563eb;color:#fff;cursor:pointer}
button:disabled{opacity:.55}
.error{color:#dc2626;font-size:13px;min-height:18px;margin-top:10px}
.hidden{display:none}
</style>
</head>
<body>
<div class="card">
  <h1>QwenPaw Mobile Pairing</h1>
  <p id="hint">正在验证配对信息…</p>
  <input id="pin" class="hidden" inputmode="numeric" autocomplete="one-time-code" maxlength="6" aria-label="6 位 PIN 码" placeholder="PIN">
  <button id="confirm" class="hidden">连接到电脑</button>
  <p id="error" class="error" role="alert"></p>
</div>
<script>
const params = new URLSearchParams(location.search);
const sid = params.get("sid") || "";
const code = params.get("code") || "";
const hint = document.getElementById("hint");
const pinInput = document.getElementById("pin");
const confirmButton = document.getElementById("confirm");
const errorBox = document.getElementById("error");
async function exchange(pin) {
  const response = await fetch("/m/exchange", {
    method: "POST",
    headers: {"content-type": "application/json"},
    body: JSON.stringify({sid, code, pin: pin || null}),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(body.detail || "pairing_failed");
  }
  return body;
}
function fail(message) {
  hint.textContent = "无法完成配对";
  errorBox.textContent = message;
}
(async () => {
  if (!sid || !code) { fail("配对链接不完整"); return; }
  try {
    const infoResponse = await fetch("/m/session-info?sid=" + encodeURIComponent(sid));
    if (!infoResponse.ok) { fail("二维码已过期，请在电脑上重新生成"); return; }
    const info = await infoResponse.json();
    if (info.requires_pin) {
      hint.textContent = "请输入电脑上这张二维码对应的 6 位 PIN 码";
      pinInput.classList.remove("hidden");
      confirmButton.classList.remove("hidden");
      confirmButton.addEventListener("click", async () => {
        const pin = pinInput.value.trim();
        if (!/^[0-9]{6}$/.test(pin)) {
          errorBox.textContent = "请输入 6 位数字 PIN 码";
          pinInput.focus();
          return;
        }
        errorBox.textContent = "";
        confirmButton.disabled = true;
        try {
          const result = await exchange(pin);
          complete(result);
        } catch (error) {
          confirmButton.disabled = false;
          if (error.message === "invalid_pin") {
            errorBox.textContent = "PIN 码不正确，请核对电脑上的 6 位数字";
            pinInput.select();
          } else if (["invalid_code", "pairing_expired", "pairing_locked"].includes(error.message)) {
            fail("请在电脑上重新生成二维码，再用手机扫描");
          } else {
            fail("无法连接，请重试");
          }
        }
      });
      return;
    }
    const result = await exchange(null);
    complete(result);
  } catch (error) { fail("网络错误，请重试"); }
})();
function complete(result) {
  try { localStorage.setItem("qwenpaw_auth_token", result.token); }
  catch (error) { fail("此浏览器无法保存登录状态"); return; }
  location.replace("/");
}
</script>
</body>
</html>
"""


class ExchangeBody(BaseModel):
    """Phone-side one-shot credential exchange."""

    model_config = ConfigDict(extra="forbid")
    sid: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=1, max_length=128)
    pin: str | None = Field(default=None, min_length=6, max_length=6)
    device_name: str | None = Field(default=None, max_length=64)


def _extract_token(request: Request) -> str | None:
    authorization = request.headers.get("Authorization", "")
    if authorization.startswith("Bearer "):
        return authorization[7:]
    return request.query_params.get("token")


def _is_public_path(path: str) -> bool:
    return (
        path.startswith("/m/")
        or path
        in {
            "/",
            "/assets",
            "/favicon.ico",
            "/favicon.svg",
            "/logo.png",
            "/qwenpaw-symbol.svg",
        }
        or path.startswith("/assets/")
    )


def _filtered_request_headers(request: Request) -> dict[str, str]:
    headers: dict[str, str] = {}
    for name, value in request.headers.items():
        lower = name.lower()
        if lower in {
            "host",
            "connection",
            "content-length",
            "transfer-encoding",
            "keep-alive",
            "proxy-authorization",
            "proxy-authenticate",
            "te",
            "upgrade",
        }:
            continue
        if lower.startswith("sec-") or lower == "x-qwenpaw-runtime-token":
            continue
        headers[name] = value
    return headers


def _filtered_response_headers(response: httpx.Response) -> dict[str, str]:
    return {
        name: value
        for name, value in response.headers.items()
        if name.lower()
        not in {
            "connection",
            "content-length",
            "transfer-encoding",
            "keep-alive",
        }
    }


def create_gateway_app(
    *,
    backend_port: int,
    store: MobileStore,
    proxy_client: httpx.AsyncClient,
    allowed_hosts: set[str],
    max_ws_size: int = 10 * 1024 * 1024,
) -> FastAPI:
    """Build the phone-facing bridge application."""

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.backend_port = backend_port
    app.state.store = store
    app.state.proxy_client = proxy_client
    app.state.allowed_hosts = allowed_hosts

    @app.middleware("http")
    async def validate_host(request: Request, call_next):
        if request.method == "OPTIONS":
            return await call_next(request)
        host = request.headers.get("host", "").split(":", 1)[0].lower()
        if host not in allowed_hosts:
            return JSONResponse(
                {"detail": "Host not allowed"},
                status_code=status.HTTP_404_NOT_FOUND,
            )
        origin = request.headers.get("origin")
        if origin:
            from urllib.parse import urlsplit

            origin_host = urlsplit(origin).hostname or ""
            if origin_host.lower() not in allowed_hosts:
                return JSONResponse(
                    {"detail": "Origin not allowed"},
                    status_code=status.HTTP_403_FORBIDDEN,
                )
        return await call_next(request)

    @app.get("/m/bridge", response_class=HTMLResponse)
    async def bridge() -> HTMLResponse:
        return HTMLResponse(
            _BRIDGE_HTML,
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/m/session-info")
    async def session_info(sid: str) -> dict[str, Any]:
        session = store.get_pairing(sid)
        now_invalid = session is None or session.consumed or session.is_expired()
        if now_invalid:
            raise HTTPException(status_code=404, detail="pairing_expired")
        assert session is not None
        return {
            "mode": session.mode,
            "requires_pin": session.pin is not None,
            "expires_at": session.expires_at,
        }

    @app.post("/m/exchange")
    async def exchange(body: ExchangeBody) -> dict[str, Any]:
        try:
            session = store.consume_pairing(
                sid=body.sid,
                code=body.code,
                pin=body.pin,
            )
        except PairingExchangeError as exc:
            status_code = {
                "pairing_expired": status.HTTP_404_NOT_FOUND,
                "pairing_locked": status.HTTP_423_LOCKED,
                "invalid_code": status.HTTP_401_UNAUTHORIZED,
                "invalid_pin": status.HTTP_401_UNAUTHORIZED,
            }.get(exc.reason, status.HTTP_400_BAD_REQUEST)
            raise HTTPException(
                status_code=status_code,
                detail=exc.reason,
            ) from exc
        service = app.state.mobile_service
        result = await service.issue_device_token(
            owner=session.owner,
            mode=session.mode,
            device_name=body.device_name or session.device_name,
        )
        return result

    @app.get("/{path:path}")
    @app.post("/{path:path}")
    @app.put("/{path:path}")
    @app.patch("/{path:path}")
    @app.delete("/{path:path}")
    async def proxy(path: str, request: Request):
        token = _extract_token(request)
        if not token:
            if _is_public_path(request.url.path):
                return await _proxy_request(request)
            return JSONResponse(
                {"detail": "Not authenticated"},
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        if verify_token(token) is None:
            if _is_public_path(request.url.path):
                return await _proxy_request(request)
            return JSONResponse(
                {"detail": "Invalid or expired token"},
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        if store.device_for_token(token) is None:
            return JSONResponse(
                {"detail": "Device not paired or revoked"},
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        return await _proxy_request(request)

    async def _proxy_request(request: Request) -> Response:
        raw_path = request.scope.get("raw_path")
        if isinstance(raw_path, bytes):
            raw_path = raw_path.decode("ascii")
        if not raw_path:
            raw_path = request.url.path
        target = f"http://127.0.0.1:{backend_port}{raw_path}"
        if request.url.query:
            target = f"{target}?{request.url.query}"
        client: httpx.AsyncClient = app.state.proxy_client
        has_body = request.method not in {"GET", "HEAD", "OPTIONS", "DELETE"}
        upstream_request = client.build_request(
            request.method,
            target,
            headers=_filtered_request_headers(request),
            content=request.stream() if has_body else None,
        )
        try:
            upstream = await client.send(upstream_request, stream=True)
        except httpx.RequestError:
            return JSONResponse(
                {"detail": "QwenPaw backend unavailable"},
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return StreamingResponse(
            upstream.aiter_raw(),
            status_code=upstream.status_code,
            headers=_filtered_response_headers(upstream),
            background=BackgroundTask(_close_response, upstream),
        )

    async def _close_response(response: httpx.Response) -> None:
        await response.aclose()

    @app.websocket("/{path:path}")
    async def proxy_ws(websocket: WebSocket, path: str) -> None:
        host = websocket.headers.get("host", "").split(":", 1)[0].lower()
        if host not in allowed_hosts:
            await websocket.close(code=4403)
            return
        token = _extract_token(websocket)
        if (
            not token
            or verify_token(token) is None
            or store.device_for_token(token) is None
        ):
            await websocket.close(code=4401)
            return
        if not await validate_websocket_origin(websocket):
            await websocket.close(code=4403)
            return
        query = websocket.url.query
        raw_path = websocket.scope.get("raw_path")
        if isinstance(raw_path, bytes):
            raw_path = raw_path.decode("ascii")
        if not raw_path:
            raw_path = websocket.url.path
        upstream_url = f"ws://127.0.0.1:{backend_port}{raw_path}"
        if query:
            upstream_url = f"{upstream_url}?{query}"
        headers = _filtered_websocket_headers(websocket)
        if not query or "token=" not in query:
            headers.setdefault("Authorization", f"Bearer {token}")
        from ..hub.websocket_proxy import relay_websocket

        await relay_websocket(
            websocket,
            upstream_url,
            headers=headers,
            max_size=max_ws_size,
        )

    def _filtered_websocket_headers(socket: WebSocket) -> dict[str, str]:
        return {
            name: value
            for name, value in socket.headers.items()
            if name.lower()
            not in {
                "host",
                "connection",
                "upgrade",
                "sec-websocket-key",
                "sec-websocket-version",
                "sec-websocket-extensions",
                "x-qwenpaw-runtime-token",
            }
            and not name.lower().startswith("sec-")
        }

    async def validate_websocket_origin(websocket: WebSocket) -> bool:
        origin = websocket.headers.get("origin")
        if not origin:
            return True
        from urllib.parse import urlsplit

        origin_host = urlsplit(origin).hostname or ""
        return origin_host.lower() in allowed_hosts

    return app
