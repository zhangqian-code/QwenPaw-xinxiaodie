# -*- coding: utf-8 -*-
"""Unit tests for the mobile bridge gateway."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import gzip
import time
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.testclient import TestClient

from qwenpaw.app import auth as auth_module
from qwenpaw import constant as constant_module
from qwenpaw.mobile import service as service_module
from qwenpaw.mobile import store as store_module
from qwenpaw.mobile.gateway_app import create_gateway_app
from qwenpaw.mobile.service import MobileGatewayService
from qwenpaw.mobile.store import MobileStore


@pytest.fixture
def isolated_secret_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    secret_dir = tmp_path / "secret"
    monkeypatch.setattr(constant_module, "SECRET_DIR", secret_dir)
    monkeypatch.setattr(auth_module, "AUTH_FILE", secret_dir / "auth.json")
    # store/service bind SECRET_DIR at import time, so patching constant alone
    # would let default-constructed stores read and write the real registry.
    monkeypatch.setattr(store_module, "SECRET_DIR", secret_dir)
    monkeypatch.setattr(service_module, "SECRET_DIR", secret_dir)
    return secret_dir


@pytest.fixture
def store(tmp_path: Path) -> MobileStore:
    return MobileStore(tmp_path / "devices.json")


@pytest.fixture
def backend_app() -> FastAPI:
    app = FastAPI()

    @app.get("/api/healthz")
    async def healthz():
        return {"status": "ok"}

    @app.get("/api/me")
    async def me():
        return {"token_forwarded": True}

    @app.get("/assets/compressed.js")
    async def compressed_asset():
        return Response(
            gzip.compress(b"window.mobileGatewayLoaded = true;"),
            media_type="application/javascript",
            headers={"Content-Encoding": "gzip"},
        )

    return app


class FakeService:
    """Minimal service stand-in used by gateway-app unit tests."""

    def __init__(self, store: MobileStore) -> None:
        self.store = store

    async def issue_device_token(self, *, owner, mode, device_name):
        token = auth_module.create_token(owner)
        device = self.store.register_device(
            token=token,
            name=device_name,
            owner=owner,
            mode=mode,
        )
        return {
            "token": token,
            "device_id": device.device_id,
            "expires_at": device.expires_at,
            "expires_in": max(0, device.expires_at - int(time.time())),
        }


def _make_gateway(
    store: MobileStore,
    backend_app: FastAPI,
) -> FastAPI:
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=backend_app),
        base_url="http://127.0.0.1:9",
    )
    app = create_gateway_app(
        backend_port=9,
        store=store,
        proxy_client=client,
        allowed_hosts={"testserver", "127.0.0.1"},
    )
    app.state.mobile_service = FakeService(store)
    return app


def _create_session(store: MobileStore, *, mode: str = "lan") -> tuple[str, str]:
    session = store.create_pairing(
        owner="user",
        mode=mode,
        scan_url="pending",
        ttl_seconds=300,
        require_pin=(mode == "public"),
        device_name="Phone",
    )
    session.scan_url = (
        f"http://127.0.0.1:9/m/bridge?sid={session.sid}&code={session.code}"
    )
    return session.sid, session.code


def test_pairing_and_proxy_flow(
    isolated_secret_dir: Path,
    store: MobileStore,
    backend_app: FastAPI,
) -> None:
    gateway = _make_gateway(store, backend_app)
    client = TestClient(gateway)
    sid, code = _create_session(store)

    info = client.get(f"/m/session-info?sid={sid}").json()
    assert info["requires_pin"] is False

    exchange = client.post(
        "/m/exchange",
        json={"sid": sid, "code": code, "device_name": "Pixel"},
    )
    assert exchange.status_code == 200
    token = exchange.json()["token"]

    assert client.get("/api/healthz").status_code == 401
    forwarded = client.get(
        "/api/healthz",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert forwarded.status_code == 200
    assert forwarded.json() == {"status": "ok"}

    devices = store.list_devices()
    assert devices and devices[0]["name"] == "Pixel"
    assert "token_hash" not in devices[0]


def test_proxy_preserves_content_encoding_for_raw_streams(
    store: MobileStore,
    backend_app: FastAPI,
) -> None:
    gateway = _make_gateway(store, backend_app)
    client = TestClient(gateway)

    response = client.get("/assets/compressed.js")

    assert response.status_code == 200
    assert response.headers["content-encoding"] == "gzip"
    assert response.text == "window.mobileGatewayLoaded = true;"


def test_pairing_code_is_one_shot(
    isolated_secret_dir: Path,
    store: MobileStore,
    backend_app: FastAPI,
) -> None:
    gateway = _make_gateway(store, backend_app)
    client = TestClient(gateway)
    sid, code = _create_session(store)
    first = client.post("/m/exchange", json={"sid": sid, "code": code})
    second = client.post("/m/exchange", json={"sid": sid, "code": code})
    assert first.status_code == 200
    assert second.status_code == 404


def test_pairing_rejects_wrong_code_without_consuming_session(
    isolated_secret_dir: Path,
    store: MobileStore,
    backend_app: FastAPI,
) -> None:
    gateway = _make_gateway(store, backend_app)
    client = TestClient(gateway)
    sid, code = _create_session(store)

    rejected = client.post(
        "/m/exchange",
        json={"sid": sid, "code": "wrong-code"},
    )
    accepted = client.post(
        "/m/exchange",
        json={"sid": sid, "code": code},
    )

    assert rejected.status_code == 401
    assert rejected.json()["detail"] == "invalid_code"
    assert accepted.status_code == 200


def test_pairing_consumption_is_atomic(store: MobileStore) -> None:
    sid, code = _create_session(store)

    def consume() -> str:
        try:
            store.consume_pairing(sid=sid, code=code, pin=None)
        except ValueError as exc:
            return str(exc)
        return "consumed"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: consume(), range(2)))

    assert sorted(results) == ["consumed", "pairing_expired"]


def test_bridge_uses_public_pin_field_and_keeps_token_out_of_url(
    store: MobileStore,
    backend_app: FastAPI,
) -> None:
    client = TestClient(_make_gateway(store, backend_app))

    html = client.get("/m/bridge").text

    assert "info.requires_pin" in html
    assert "info.requiresPin" not in html
    assert 'location.replace("/")' in html
    assert "/?token=" not in html


def test_public_pairing_accepts_correct_pin(
    isolated_secret_dir: Path,
    store: MobileStore,
    backend_app: FastAPI,
) -> None:
    gateway = _make_gateway(store, backend_app)
    client = TestClient(gateway)
    sid, code = _create_session(store, mode="public")
    session = store.get_pairing(sid)
    assert session is not None and session.pin is not None

    response = client.post(
        "/m/exchange",
        json={"sid": sid, "code": code, "pin": session.pin},
    )

    assert response.status_code == 200
    assert response.json()["expires_in"] > 0


def test_invalid_pin_locks_pairing(
    isolated_secret_dir: Path,
    store: MobileStore,
    backend_app: FastAPI,
) -> None:
    gateway = _make_gateway(store, backend_app)
    client = TestClient(gateway)
    sid, code = _create_session(store, mode="public")

    for _ in range(5):
        response = client.post(
            "/m/exchange",
            json={"sid": sid, "code": code, "pin": "000000"},
        )
        assert response.status_code in {401, 423}
    locked = client.post(
        "/m/exchange",
        json={"sid": sid, "code": code, "pin": "000000"},
    )
    assert locked.status_code == 404


def test_revoked_device_cannot_proxy(
    isolated_secret_dir: Path,
    store: MobileStore,
    backend_app: FastAPI,
) -> None:
    gateway = _make_gateway(store, backend_app)
    client = TestClient(gateway)
    sid, code = _create_session(store)
    exchange = client.post(
        "/m/exchange",
        json={"sid": sid, "code": code},
    ).json()
    token = exchange["token"]

    service = FakeService(store)
    assert service.store is not None
    device = store.list_devices()[0]
    jti = store.get_device(device["device_id"]).jti
    assert auth_module.revoke_token_id(jti, int(time.time()) + 60)
    response = client.get(
        "/api/healthz",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 401


def test_desktop_token_is_not_a_mobile_token(
    isolated_secret_dir: Path,
    store: MobileStore,
    backend_app: FastAPI,
) -> None:
    gateway = _make_gateway(store, backend_app)
    client = TestClient(gateway)
    desktop_token = auth_module.create_token("user")
    response = client.get(
        "/api/healthz",
        headers={"Authorization": f"Bearer {desktop_token}"},
    )
    assert response.status_code == 401


def test_publish_rewrites_scan_url(
    isolated_secret_dir: Path,
    store: MobileStore,
    tmp_path: Path,
) -> None:
    service = MobileGatewayService(
        backend_port=9,
        store=store,
        port_file=tmp_path / "gateway.port",
    )
    sid, _ = _create_session(store, mode="public")
    stable = "https://hub.example.com/m/go/0123456789abcdef"
    payload = service.publish_pairing(sid, stable)
    assert payload["scan_url"] == stable
    assert payload["qr_image"]

    with pytest.raises(ValueError):
        service.publish_pairing(sid, "https://hub.example.com/evil")


def test_store_persists_devices(
    isolated_secret_dir: Path,
    tmp_path: Path,
) -> None:
    path = tmp_path / "devices.json"
    store = MobileStore(path)
    token = auth_module.create_token("user")
    store.register_device(
        token=token,
        name="iPhone",
        owner="user",
        mode="lan",
    )
    reloaded = MobileStore(path)
    assert reloaded.list_devices()[0]["name"] == "iPhone"
    assert reloaded.device_for_token(token) is not None
    assert reloaded.device_for_token("not-a-token") is None


def test_service_validate_stable_url_rejects_open_redirects(
    isolated_secret_dir: Path,
) -> None:
    invalid = [
        "http://hub.example.com/m/go/user",
        "https://hub.example.com/m/go/user?x=1",
        "https://hub.example.com/m/go/user#fragment",
        "https://user:pass@hub.example.com/m/go/user",
        "https://hub.example.com/m/go/../other",
        "https://hub.example.com/m/go/",
        "https://hub.example.com/api/anything",
    ]
    for url in invalid:
        with pytest.raises(ValueError):
            service_module._validate_stable_url(url)  # noqa: SLF001


async def test_start_lan_mode_serves_real_requests(
    isolated_secret_dir: Path,
    store: MobileStore,
    tmp_path: Path,
) -> None:
    """Regression: start() must work with the bundled uvicorn.

    uvicorn's ``Server.started`` was a plain bool for years (uvicorn 0.54
    still ships the bool shape); treating it as an ``asyncio.Event``
    (``started.wait()``) crashed start() in the packaged app. This test
    drives the real server, so the request must share its event loop.
    """
    service = MobileGatewayService(
        backend_port=9,
        store=store,
        port_file=tmp_path / "gateway.port",
    )

    status = await service.start("lan")

    assert status["running"] is True
    assert status["mode"] == "lan"
    assert isinstance(status["gateway_port"], int)
    if status["lan_url"]:
        assert status["lan_url"].startswith("http://")

    # The gateway is a real listening server: a public /m/ route answers
    # through the host-allowlist middleware on 127.0.0.1.
    port = status["gateway_port"]
    # trust_env=False keeps loopback requests away from any configured
    # HTTP proxy, so a stopped gateway surfaces as a transport error.
    async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
        response = await client.get(
            f"http://127.0.0.1:{port}/m/session-info",
            params={"sid": "does-not-exist"},
        )
        assert response.status_code == 404

    stopped = await service.stop()
    assert stopped == {"running": False}

    # A fresh connection (no keep-alive reuse) must be refused after stop.
    async with httpx.AsyncClient(timeout=5, trust_env=False) as closed:
        with pytest.raises(httpx.TransportError):
            await closed.get(
                f"http://127.0.0.1:{port}/m/session-info",
                params={"sid": "does-not-exist"},
            )
