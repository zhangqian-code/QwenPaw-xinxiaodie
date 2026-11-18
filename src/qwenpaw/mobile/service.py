# -*- coding: utf-8 -*-
"""Lifecycle for the phone bridge gateway and its public tunnel."""

from __future__ import annotations

import asyncio
import socket
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx
import uvicorn

from ..app.auth import create_token, revoke_token_id
from ..app.channels.qrcode_auth_handler import generate_qrcode_image
from ..constant import SECRET_DIR
from ..tunnel.cloudflare import CloudflareTunnelDriver
from ..utils.port import get_stable_port
from .gateway_app import create_gateway_app
from .store import MobileStore

DEFAULT_PAIR_TTL = 300
DEFAULT_TOKEN_TTL = 7 * 24 * 3600
_GATEWAY_START_TIMEOUT = 5.0


async def _wait_for_server_started(
    server: uvicorn.Server,
    timeout: float,
) -> None:
    """Wait until uvicorn finished binding its listening sockets.

    uvicorn exposes ``Server.started`` as a plain ``bool`` set at the end
    of ``startup()`` and only newer releases switched it to an
    ``asyncio.Event``; support both shapes so the gateway works with any
    bundled uvicorn.
    """
    started = getattr(server, "started", None)
    if hasattr(started, "wait"):
        await asyncio.wait_for(started.wait(), timeout=timeout)
        return
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not server.started:
        if server.should_exit:
            raise RuntimeError("mobile gateway server exited during startup")
        if loop.time() >= deadline:
            raise asyncio.TimeoutError()
        await asyncio.sleep(0.05)


@dataclass
class GatewayRuntime:
    """Runtime snapshot returned by ``status()``."""

    mode: str
    port: int
    lan_url: str | None
    public_url: str | None
    tunnel_pid: int | None

    def as_dict(self) -> dict[str, Any]:
        tunnel = None
        if self.public_url:
            tunnel = {
                "public_url": self.public_url,
                "pid": self.tunnel_pid,
            }
        return {
            "running": True,
            "mode": self.mode,
            "gateway_port": self.port,
            "lan_url": self.lan_url,
            "public_url": self.public_url,
            "tunnel": tunnel,
        }


class MobileGatewayService:
    """Own the second uvicorn server plus optional Cloudflare tunnel."""

    def __init__(
        self,
        *,
        backend_port: int,
        store: MobileStore | None = None,
        port_file: Path | str | None = None,
        tunnel_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.backend_port = backend_port
        self.store = store or MobileStore()
        self._port_file = (
            Path(port_file) if port_file else (SECRET_DIR / "mobile_gateway_port")
        )
        self._tunnel_factory = tunnel_factory or CloudflareTunnelDriver
        self._server: uvicorn.Server | None = None
        self._server_task: asyncio.Task | None = None
        self._proxy_client: httpx.AsyncClient | None = None
        self._tunnel = None
        self._runtime: GatewayRuntime | None = None
        self._allowed_hosts: set[str] = set()
        self._lan_url: str | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def start(self, mode: str) -> dict[str, Any]:
        if mode not in {"lan", "public"}:
            raise ValueError("mode must be lan or public")
        async with self._lock:
            if self._runtime and self._runtime.mode == mode:
                return self._runtime.as_dict()
            if self._runtime:
                await self._stop_locked()
            host = "0.0.0.0" if mode == "lan" else "127.0.0.1"
            port, bound_socket = get_stable_port(self._port_file, host=host)
            self._allowed_hosts = {"127.0.0.1", "localhost"}
            self._proxy_client = httpx.AsyncClient(
                # The upstream is always loopback: ambient proxies must not
                # intercept it, and httpx cannot parse IPv6 NO_PROXY entries.
                trust_env=False,
                # Mobile chat and push endpoints are SSE streams that can be
                # legitimately idle for longer than 30 seconds.
                timeout=httpx.Timeout(
                    connect=5.0,
                    read=None,
                    write=30.0,
                    pool=30.0,
                ),
                limits=httpx.Limits(max_connections=20),
            )
            self._lan_url = None
            app = create_gateway_app(
                backend_port=self.backend_port,
                store=self.store,
                proxy_client=self._proxy_client,
                allowed_hosts=self._allowed_hosts,
            )
            app.state.mobile_service = self
            config = uvicorn.Config(
                app,
                host=host,
                port=port,
                log_level="warning",
                access_log=False,
                lifespan="off",
            )
            server = uvicorn.Server(config)
            task = asyncio.create_task(
                server.serve(sockets=[bound_socket])
                if bound_socket is not None
                else server.serve(),
                name=f"mobile-gateway-{mode}",
            )
            try:
                await _wait_for_server_started(server, _GATEWAY_START_TIMEOUT)
            except (asyncio.TimeoutError, Exception) as exc:
                server.should_exit = True
                try:
                    await asyncio.wait_for(task, timeout=2)
                except (asyncio.TimeoutError, Exception):
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass
                await self._cleanup_resources()
                raise RuntimeError(f"mobile gateway failed to start: {exc}") from exc
            self._server = server
            self._server_task = task
            if mode == "lan":
                lan_ip = _detect_lan_ip()
                if lan_ip:
                    self._lan_url = f"http://{lan_ip}:{port}"
                    self._allowed_hosts.add(lan_ip)
            else:
                try:
                    self._tunnel = self._tunnel_factory()
                    info = await self._tunnel.start(port)
                except Exception as exc:
                    await self._stop_locked()
                    raise RuntimeError(f"public tunnel failed to start: {exc}") from exc
                tunnel_host = urlsplit(info.public_url).hostname
                if tunnel_host:
                    self._allowed_hosts.add(tunnel_host.lower())
            self._runtime = GatewayRuntime(
                mode=mode,
                port=port,
                lan_url=self._lan_url,
                public_url=(
                    self._tunnel.get_public_url() if self._tunnel is not None else None
                ),
                tunnel_pid=(
                    self._tunnel.get_info().pid if self._tunnel is not None else None
                ),
            )
            return self._runtime.as_dict()

    async def stop(self) -> dict[str, Any]:
        async with self._lock:
            if not self._runtime:
                return {"running": False}
            await self._stop_locked()
        return {"running": False}

    async def _stop_locked(self) -> None:
        server = self._server
        task = self._server_task
        if server is not None:
            server.should_exit = True
        if task is not None:
            try:
                await asyncio.wait_for(task, timeout=5)
            except asyncio.TimeoutError:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            except asyncio.CancelledError:
                raise
        await self._cleanup_resources()
        self.store.clear_pairings()

    async def _cleanup_resources(self) -> None:
        if self._tunnel is not None:
            try:
                await self._tunnel.stop()
            except Exception:  # pragma: no cover - best-effort cleanup
                pass
            self._tunnel = None
        if self._proxy_client is not None:
            try:
                await self._proxy_client.aclose()
            except Exception:  # pragma: no cover - best-effort cleanup
                pass
            self._proxy_client = None
        self._server = None
        self._server_task = None
        self._runtime = None
        self._lan_url = None
        self._allowed_hosts = set()

    def status(self) -> dict[str, Any]:
        if not self._runtime:
            return {"running": False}
        return self._runtime.as_dict()

    # ------------------------------------------------------------------
    # Pairing
    # ------------------------------------------------------------------
    async def create_pairing(
        self,
        *,
        owner: str,
        mode: str,
        device_name: str,
        ttl_seconds: int = DEFAULT_PAIR_TTL,
    ) -> dict[str, Any]:
        runtime = self._runtime
        if not runtime or runtime.mode != mode:
            raise RuntimeError(f"gateway is not running in {mode} mode")
        base = (
            runtime.public_url
            if mode == "public" and runtime.public_url
            else self._lan_url
        )
        if not base:
            raise RuntimeError("no reachable base URL for pairing")
        session = self.store.create_pairing(
            owner=owner,
            mode=mode,
            scan_url="pending",
            ttl_seconds=ttl_seconds,
            require_pin=(mode == "public"),
            device_name=device_name,
        )
        session.scan_url = f"{base}/m/bridge?sid={session.sid}&code={session.code}"
        return self._pairing_payload(session)

    def publish_pairing(
        self,
        sid: str,
        stable_url: str,
    ) -> dict[str, Any]:
        _validate_stable_url(stable_url)
        session = self.store.publish_pairing(sid, stable_url)
        if session is None:
            raise KeyError("pairing session not found")
        return self._pairing_payload(session)

    async def issue_device_token(
        self,
        *,
        owner: str,
        mode: str,
        device_name: str,
        ttl_seconds: int = DEFAULT_TOKEN_TTL,
    ) -> dict[str, Any]:
        token = create_token(owner, expiry_seconds=ttl_seconds)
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

    def revoke_device(self, device_id: str) -> bool:
        device = self.store.revoke_device(device_id)
        if device is None:
            return False
        revoke_token_id(device.jti, device.expires_at)
        return True

    def _pairing_payload(self, session: Any) -> dict[str, Any]:
        payload = {
            "session_id": session.sid,
            "code": session.code,
            "mode": session.mode,
            "scan_url": session.scan_url,
            "expires_at": session.expires_at,
            "expires_in": max(0, int(session.expires_at - session.created_at)),
        }
        if session.pin:
            payload["pin"] = session.pin
        try:
            payload["qr_image"] = generate_qrcode_image(session.scan_url)
        except Exception:
            # The URL still works if the local QR encoder is unavailable.
            payload["qr_image"] = None
        return payload


def _detect_lan_ip() -> str | None:
    """Best-effort LAN IPv4 without sending packets."""
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # A connected UDP socket selects the default route address without
        # transmitting anything.
        sock.connect(("10.255.255.255", 1))
        return sock.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return None
    finally:
        if sock is not None:
            sock.close()


def _validate_stable_url(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https":
        raise ValueError("stable URL must be https")
    if not parsed.hostname:
        raise ValueError("stable URL must have a hostname")
    if (
        parsed.username is not None
        or parsed.password is not None
        or "@" in parsed.netloc
    ):
        raise ValueError("stable URL must not contain userinfo")
    try:
        if parsed.port is not None:
            raise ValueError("stable URL must not contain a port")
    except ValueError as exc:
        raise ValueError("stable URL must not contain a port") from exc
    if parsed.query or parsed.fragment:
        raise ValueError("stable URL must not contain query or fragment")
    path = parsed.path or "/"
    if path == "/m/go":
        raise ValueError("stable URL must include a user id")
    if not path.startswith("/m/go/") or len(path) > 80:
        raise ValueError("stable URL must be /m/go/<user id>")
    tail = path[len("/m/go/") :]
    if not tail or any(not c.isalnum() and c not in "-_" for c in tail):
        raise ValueError("stable URL must be /m/go/<user id>")
