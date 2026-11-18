# -*- coding: utf-8 -*-
"""Real-socket smoke tests for the mobile bridge gateway.

Unlike ``test_gateway.py`` (ASGI-level via TestClient), these tests boot
two real uvicorn servers over TCP — a stub loopback backend and the
gateway itself via :class:`MobileGatewayService` — and walk the entire
phone onboarding chain exactly as a phone would over the network:

pair → exchange token → authenticated proxy request → replay denied →
revoke → token dead → gateway stop → port released.
"""

from __future__ import annotations

import asyncio
import socket
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi import FastAPI, Request

from qwenpaw import constant as constant_module
from qwenpaw.app import auth as auth_module
from qwenpaw.mobile import service as service_module
from qwenpaw.mobile import store as store_module
from qwenpaw.mobile.service import MobileGatewayService


@pytest.fixture
def isolated_secret_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    secret_dir = tmp_path / "secret"
    monkeypatch.setattr(constant_module, "SECRET_DIR", secret_dir)
    monkeypatch.setattr(auth_module, "AUTH_FILE", secret_dir / "auth.json")
    # store/service bind SECRET_DIR at import time, so patching constant alone
    # would let default-constructed stores read and write the real registry.
    monkeypatch.setattr(store_module, "SECRET_DIR", secret_dir)
    monkeypatch.setattr(service_module, "SECRET_DIR", secret_dir)
    return secret_dir


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def _start_uvicorn(app: FastAPI, port: int) -> tuple[uvicorn.Server, asyncio.Task]:
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
        lifespan="off",
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    started = getattr(server, "started", None)
    deadline = asyncio.get_running_loop().time() + 5.0
    if hasattr(started, "wait"):
        await asyncio.wait_for(started.wait(), timeout=5.0)
    else:
        while not server.started:
            if server.should_exit:
                raise RuntimeError("stub backend exited during startup")
            if asyncio.get_running_loop().time() >= deadline:
                raise asyncio.TimeoutError()
            await asyncio.sleep(0.05)
    return server, task


@pytest.fixture
def stub_backend() -> FastAPI:
    app = FastAPI()

    @app.get("/api/smoke/ping")
    async def ping():
        return {"backend": "ok"}

    @app.post("/api/smoke/echo")
    async def echo(request: Request):
        body = await request.json()
        return {
            "echo": body,
            "authorization": request.headers.get("authorization", ""),
        }

    return app


async def test_lan_pairing_full_chain_over_real_sockets(
    isolated_secret_dir: Path,
    tmp_path: Path,
    stub_backend: FastAPI,
) -> None:
    backend_port = _free_port()
    backend_server, backend_task = await _start_uvicorn(stub_backend, backend_port)
    try:
        service = MobileGatewayService(
            backend_port=backend_port,
            port_file=tmp_path / "mobile_gateway_port",
        )
        status = await service.start("lan")
        assert status["running"] is True
        assert status["mode"] == "lan"
        gateway_port = status["gateway_port"]
        base = f"http://127.0.0.1:{gateway_port}"

        # Loopback targets: ambient NO_PROXY entries with IPv6 literals break httpx.
        async with httpx.AsyncClient(base_url=base, trust_env=False) as client:
            # 1) Unauthenticated API access is refused.
            resp = await client.get("/api/smoke/ping")
            assert resp.status_code == 401

            # 2) Forged Host header is rejected before any proxying.
            resp = await client.get(
                "/api/smoke/ping",
                headers={"Host": "evil.example"},
            )
            assert resp.status_code == 404

            # 3) Pairing session is created with a QR image and no PIN on LAN.
            pair = await service.create_pairing(
                owner="smoke",
                mode="lan",
                device_name="smoke phone",
            )
            sid = pair["session_id"]
            code = pair["code"]
            assert pair["qr_image"]
            assert "pin" not in pair

            # 4) The phone opens the bridge page and checks the session.
            resp = await client.get(
                "/m/bridge",
                params={"sid": sid, "code": code},
            )
            assert resp.status_code == 200
            assert "QwenPaw Mobile" in resp.text
            assert resp.headers["cache-control"] == "no-store"
            resp = await client.get("/m/session-info", params={"sid": sid})
            assert resp.status_code == 200
            assert resp.json()["requires_pin"] is False

            # 5) Exchange returns a device token.
            resp = await client.post(
                "/m/exchange",
                json={
                    "sid": sid,
                    "code": code,
                    "device_name": "smoke phone",
                },
            )
            assert resp.status_code == 200
            payload = resp.json()
            token = payload["token"]
            device_id = payload["device_id"]
            assert payload["expires_in"] > 0

            # 6) The one-shot pairing code cannot be replayed.
            resp = await client.post("/m/exchange", json={"sid": sid, "code": code})
            assert resp.status_code in {401, 404}

            # 7) Authenticated requests reach the real backend over TCP.
            resp = await client.get(
                "/api/smoke/ping",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp.status_code == 200
            assert resp.json() == {"backend": "ok"}
            resp = await client.post(
                "/api/smoke/echo",
                json={"hello": "mobile"},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp.status_code == 200
            assert resp.json()["echo"] == {"hello": "mobile"}

            # 8) Token as a query parameter also authenticates.
            resp = await client.get("/api/smoke/ping", params={"token": token})
            assert resp.status_code == 200

            # 9) Revoking the device kills its token immediately.
            assert service.revoke_device(device_id) is True
            resp = await client.get(
                "/api/smoke/ping",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp.status_code == 401
            assert service.revoke_device(device_id) is False

        await service.stop()
        assert service.status() == {"running": False}

        # 10) After stop, the gateway port refuses new connections.
        with pytest.raises(httpx.ConnectError):
            async with httpx.AsyncClient(trust_env=False) as raw:
                await raw.get(f"{base}/m/bridge")
    finally:
        backend_server.should_exit = True
        try:
            await asyncio.wait_for(backend_task, timeout=5)
        except asyncio.TimeoutError:
            backend_task.cancel()
            try:
                await backend_task
            except asyncio.CancelledError:
                pass


async def test_public_mode_requires_pin_over_real_sockets(
    isolated_secret_dir: Path,
    tmp_path: Path,
    stub_backend: FastAPI,
) -> None:
    """Public pairing enforces the 6-digit PIN through the real stack."""

    class _FakeTunnelInfo:
        public_url = "https://fake-tunnel.example.com"
        public_wss_url = "wss://fake-tunnel.example.com"
        pid = None

    class _FakeTunnel:
        def __init__(self) -> None:
            self.stopped = False

        async def start(self, port: int) -> _FakeTunnelInfo:
            return _FakeTunnelInfo()

        def get_public_url(self) -> str:
            return "https://fake-tunnel.example.com"

        def get_info(self) -> _FakeTunnelInfo:
            return _FakeTunnelInfo()

        async def stop(self) -> None:
            self.stopped = True

    backend_port = _free_port()
    backend_server, backend_task = await _start_uvicorn(stub_backend, backend_port)
    try:
        service = MobileGatewayService(
            backend_port=backend_port,
            port_file=tmp_path / "mobile_gateway_port",
            tunnel_factory=_FakeTunnel,
        )
        status = await service.start("public")
        assert status["running"] is True
        assert status["public_url"] == "https://fake-tunnel.example.com"

        pair = await service.create_pairing(
            owner="smoke",
            mode="public",
            device_name="smoke phone",
        )
        assert pair["pin"]
        assert pair["scan_url"].startswith("https://fake-tunnel.example.com/m/bridge")
        sid = pair["session_id"]
        code = pair["code"]
        pin = pair["pin"]

        # The fake tunnel host is allowed by the host middleware.
        base = f"http://127.0.0.1:{status['gateway_port']}"
        async with httpx.AsyncClient(base_url=base, trust_env=False) as client:
            resp = await client.get("/m/session-info", params={"sid": sid})
            assert resp.json()["requires_pin"] is True

            # Wrong PIN is rejected without consuming the session.
            resp = await client.post(
                "/m/exchange",
                json={"sid": sid, "code": code, "pin": "000000"},
            )
            assert resp.status_code == 401
            assert resp.json()["detail"] == "invalid_pin"

            # Correct PIN exchanges successfully.
            resp = await client.post(
                "/m/exchange",
                json={"sid": sid, "code": code, "pin": pin},
            )
            assert resp.status_code == 200
            token = resp.json()["token"]

            # PIN-protected token still proxies to the backend.
            resp = await client.get(
                "/api/smoke/ping",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp.status_code == 200
            assert resp.json() == {"backend": "ok"}

        await service.stop()
        assert service.status() == {"running": False}
    finally:
        backend_server.should_exit = True
        try:
            await asyncio.wait_for(backend_task, timeout=5)
        except asyncio.TimeoutError:
            backend_task.cancel()
            try:
                await backend_task
            except asyncio.CancelledError:
                pass
