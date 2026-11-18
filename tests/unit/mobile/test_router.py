# -*- coding: utf-8 -*-
"""Tests for the desktop-side ``/api/mobile/*`` management router."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from qwenpaw import constant as constant_module
from qwenpaw.app import auth as auth_module
from qwenpaw.app.routers.mobile_gateway import router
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


class _StubService(MobileGatewayService):
    """In-memory stand-in: no sockets, no tunnels, recorded calls."""

    def __init__(self) -> None:
        super().__init__(backend_port=1)
        self.started: list[str] = []
        self.stop_calls = 0
        self.pair_calls: list[dict[str, Any]] = []
        self.published: list[tuple[str, str]] = []
        self.revoked: list[str] = []
        self.running_mode: str | None = "lan"

    async def start(self, mode: str) -> dict[str, Any]:
        self.started.append(mode)
        self.running_mode = mode
        return {
            "running": True,
            "mode": mode,
            "gateway_port": 41000,
            "lan_url": "http://192.0.2.10:41000",
            "public_url": None,
            "tunnel": None,
        }

    async def stop(self) -> dict[str, Any]:
        self.stop_calls += 1
        self.running_mode = None
        return {"running": False}

    def status(self) -> dict[str, Any]:
        if self.running_mode is None:
            return {"running": False}
        return {"running": True, "mode": self.running_mode}

    async def create_pairing(self, **kwargs: Any) -> dict[str, Any]:
        self.pair_calls.append(kwargs)
        if self.running_mode != kwargs["mode"]:
            raise RuntimeError(f"gateway is not running in {kwargs['mode']} mode")
        return {
            "session_id": "sid-1",
            "code": "code-1",
            "mode": kwargs["mode"],
            "scan_url": "http://192.0.2.10:41000/m/bridge?sid=sid-1&code=code-1",
            "expires_at": 1900000000,
            "expires_in": 300,
            "qr_image": None,
        }

    def publish_pairing(self, sid: str, stable_url: str) -> dict[str, Any]:
        self.published.append((sid, stable_url))
        # Delegate to the real implementation so URL validation and
        # store lookup behave exactly like production.
        return super().publish_pairing(sid, stable_url)

    def revoke_device(self, device_id: str) -> bool:
        self.revoked.append(device_id)
        return device_id == "dev-1"


def _client(service: _StubService | None) -> TestClient:
    app = FastAPI()
    app.state.host_api_port = 45678
    if service is not None:
        app.state.mobile_service = service
    app.include_router(router, prefix="/api")
    return TestClient(app)


def test_status_without_service(isolated_secret_dir: Path) -> None:
    with _client(None) as client:
        resp = client.get("/api/mobile/gateway/status")
        assert resp.status_code == 200
        assert resp.json() == {"running": False}


def test_stop_without_service_is_noop(isolated_secret_dir: Path) -> None:
    with _client(None) as client:
        resp = client.post("/api/mobile/gateway/stop")
        assert resp.status_code == 200
        assert resp.json() == {"running": False}


def test_start_rejects_invalid_bodies(isolated_secret_dir: Path) -> None:
    with _client(None) as client:
        assert client.post(
            "/api/mobile/gateway/start",
            json={"mode": "lan", "extra": 1},
        ).status_code == 422
        assert client.post(
            "/api/mobile/gateway/start",
            json={"mode": "wifi"},
        ).status_code == 422


def test_start_without_backend_port_is_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QWENPAW_INTERNAL_HOST_API_PORT", "")
    monkeypatch.delenv("QWENPAW_INTERNAL_HOST_API_PORT", raising=False)
    app = FastAPI()
    app.include_router(router, prefix="/api")
    with TestClient(app) as client:
        resp = client.post("/api/mobile/gateway/start", json={"mode": "lan"})
        assert resp.status_code == 503


def test_full_router_flow_with_stub_service(isolated_secret_dir: Path) -> None:
    service = _StubService()
    with _client(service) as client:
        # Start the gateway in LAN mode.
        resp = client.post("/api/mobile/gateway/start", json={"mode": "lan"})
        assert resp.status_code == 200
        assert resp.json()["running"] is True
        assert resp.json()["gateway_port"] == 41000
        assert service.started == ["lan"]

        # Status reflects the running service.
        resp = client.get("/api/mobile/gateway/status")
        assert resp.json() == {"running": True, "mode": "lan"}

        # Pairing in a mode that is not running → conflict.
        resp = client.post(
            "/api/mobile/pair",
            json={"mode": "public", "device_name": "Phone"},
        )
        assert resp.status_code == 409

        # Pairing in the running mode succeeds.
        resp = client.post(
            "/api/mobile/pair",
            json={"mode": "lan", "device_name": "Pixel 8", "ttl_seconds": 120},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["session_id"] == "sid-1"
        assert body["scan_url"].startswith("http://192.0.2.10:41000/m/bridge")
        assert service.pair_calls[-1]["device_name"] == "Pixel 8"
        assert service.pair_calls[-1]["ttl_seconds"] == 120

        # Pairing session status for the seeded store session.
        seeded = service.store.create_pairing(
            owner="user",
            mode="lan",
            scan_url="http://192.0.2.10:41000/m/bridge?sid=store-1&code=c",
            ttl_seconds=300,
            require_pin=False,
            device_name="Phone",
        )
        resp = client.get(f"/api/mobile/pair/{seeded.sid}")
        assert resp.status_code == 200
        assert resp.json()["session_id"] == seeded.sid
        assert resp.json()["consumed"] is False
        assert client.get("/api/mobile/pair/missing").status_code == 404

        # Publish rejects a non-https stable URL before touching the store.
        resp = client.post(
            "/api/mobile/pair/sid-1/publish",
            json={"stable_url": "http://hub.example.com/m/go/u1"},
        )
        assert resp.status_code == 422
        # Unknown session → 404 (validation happens first for bad URLs,
        # so use a valid https URL for the 404 case).
        resp = client.post(
            "/api/mobile/pair/missing/publish",
            json={"stable_url": "https://hub.example.com/m/go/u1"},
        )
        assert resp.status_code == 404
        # Successful publish replaces the QR target on the seeded session.
        resp = client.post(
            f"/api/mobile/pair/{seeded.sid}/publish",
            json={"stable_url": "https://hub.example.com/m/go/u1"},
        )
        assert resp.status_code == 200
        assert resp.json()["scan_url"] == "https://hub.example.com/m/go/u1"
        assert service.published[-1] == (seeded.sid, "https://hub.example.com/m/go/u1")

        # Device list and revocation.
        resp = client.get("/api/mobile/devices")
        assert resp.status_code == 200
        assert resp.json() == {"devices": []}
        assert client.delete("/api/mobile/devices/dev-1").status_code == 204
        assert service.revoked == ["dev-1"]
        assert client.delete("/api/mobile/devices/dev-x").status_code == 404

        # Stop returns to the idle state.
        resp = client.post("/api/mobile/gateway/stop")
        assert resp.json() == {"running": False}
        assert service.stop_calls == 1
