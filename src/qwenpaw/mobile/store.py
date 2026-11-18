# -*- coding: utf-8 -*-
"""Persistent device registry for mobile access.

Pairing sessions are deliberately in-memory and disappear on restart;
paired devices survive restarts so the desktop UI can show and revoke
them.  Token material itself is never persisted: only a SHA-256 digest,
the token id (jti), and expiry are stored.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import RLock
from typing import Any

from ..constant import SECRET_DIR


def _default_store_path() -> Path:
    return SECRET_DIR / "mobile_devices.json"


def _chmod_best_effort(path: Path, mode: int) -> None:
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def decode_token_payload(token: str) -> dict[str, Any] | None:
    """Return the HMAC payload of *token* without re-verifying the MAC.

    Callers must first pass the token through ``auth.verify_token``.
    """
    try:
        payload_b64 = token.split(".", 1)[0]
        # Restore the padding stripped by urlsafe encoders.
        payload_b64 += "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_b64))
    except (IndexError, ValueError, TypeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    return payload


@dataclass
class MobileDevice:
    """A phone that completed pairing."""

    device_id: str
    name: str
    owner: str
    mode: str
    token_hash: str
    jti: str
    expires_at: int
    created_at: int
    revoked: bool = False


@dataclass
class PairingSession:
    """One-shot QR pairing state (memory only)."""

    sid: str
    code: str
    owner: str
    mode: str
    pin: str | None
    created_at: float
    expires_at: float
    attempts_left: int = 5
    consumed: bool = False
    scan_url: str = ""
    published_url: str | None = None
    device_name: str = field(default_factory=lambda: "Phone")

    def is_expired(self, now: float | None = None) -> bool:
        return (time.time() if now is None else now) >= self.expires_at


class PairingExchangeError(ValueError):
    """A safe, stable failure reason for a one-shot pairing exchange."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class MobileStore:
    """Thread-safe pairing sessions plus a persisted device list."""

    def __init__(self, store_path: Path | None = None) -> None:
        self._path = Path(store_path) if store_path else _default_store_path()
        self._lock = RLock()
        self._pairings: dict[str, PairingSession] = {}
        self._devices: dict[str, MobileDevice] = {}
        self._load()

    # ------------------------------------------------------------------
    # Pairing sessions
    # ------------------------------------------------------------------
    def create_pairing(
        self,
        *,
        owner: str,
        mode: str,
        scan_url: str,
        ttl_seconds: int = 300,
        require_pin: bool,
        device_name: str = "Phone",
        max_pairings: int = 128,
    ) -> PairingSession:
        now = time.time()
        with self._lock:
            for sid, session in list(self._pairings.items()):
                if session.is_expired(now) or session.consumed:
                    del self._pairings[sid]
            if len(self._pairings) >= max_pairings:
                raise RuntimeError("Too many pending pairing sessions")
            session = PairingSession(
                sid=secrets.token_urlsafe(16),
                code=secrets.token_urlsafe(18),
                owner=owner,
                mode=mode,
                pin=f"{secrets.randbelow(1_000_000):06d}" if require_pin else None,
                created_at=now,
                expires_at=now + ttl_seconds,
                scan_url=scan_url,
                device_name=device_name,
            )
            self._pairings[session.sid] = session
            return session

    def get_pairing(self, sid: str) -> PairingSession | None:
        with self._lock:
            return self._pairings.get(sid)

    def consume_pairing(
        self,
        *,
        sid: str,
        code: str,
        pin: str | None,
    ) -> PairingSession:
        """Validate and atomically consume one pairing session.

        The check and the ``consumed`` transition share the store lock so two
        concurrent exchange requests cannot both mint a device token.
        """
        now = time.time()
        with self._lock:
            session = self._pairings.get(sid)
            if session is None or session.consumed:
                raise PairingExchangeError("pairing_expired")
            if session.is_expired(now):
                self._pairings.pop(sid, None)
                raise PairingExchangeError("pairing_expired")
            if not secrets.compare_digest(code, session.code):
                raise PairingExchangeError("invalid_code")

            supplied_pin = pin or ""
            expected_pin = session.pin or ""
            if not secrets.compare_digest(supplied_pin, expected_pin):
                session.attempts_left -= 1
                if session.attempts_left <= 0:
                    self._pairings.pop(sid, None)
                    raise PairingExchangeError("pairing_locked")
                raise PairingExchangeError("invalid_pin")

            session.consumed = True
            return session

    def publish_pairing(self, sid: str, stable_url: str) -> PairingSession | None:
        with self._lock:
            session = self._pairings.get(sid)
            if session is None:
                return None
            session.published_url = stable_url
            session.scan_url = stable_url
            return session

    def clear_pairings(self) -> None:
        with self._lock:
            self._pairings.clear()

    def clear_pairing_session(self, sid: str) -> None:
        with self._lock:
            self._pairings.pop(sid, None)

    # ------------------------------------------------------------------
    # Devices
    # ------------------------------------------------------------------
    def register_device(
        self,
        *,
        token: str,
        name: str,
        owner: str,
        mode: str,
    ) -> MobileDevice:
        payload = decode_token_payload(token)
        if payload is None:
            raise ValueError("invalid token")
        jti = payload.get("jti")
        exp = payload.get("exp")
        if not isinstance(jti, str) or not isinstance(exp, int):
            raise ValueError("invalid token")
        device = MobileDevice(
            device_id=secrets.token_hex(8),
            name=name[:64],
            owner=owner,
            mode=mode,
            token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
            jti=jti,
            expires_at=exp,
            created_at=int(time.time()),
        )
        with self._lock:
            self._devices[device.device_id] = device
            self._save()
        return device

    def list_devices(self) -> list[dict[str, Any]]:
        now = int(time.time())
        with self._lock:
            devices = [
                {
                    "device_id": device.device_id,
                    "name": device.name,
                    "mode": device.mode,
                    "created_at": device.created_at,
                    "expires_at": device.expires_at,
                    "expired": device.expires_at <= now,
                    "revoked": device.revoked,
                }
                for device in self._devices.values()
                if not device.revoked
            ]
        devices.sort(key=lambda item: item["created_at"], reverse=True)
        return devices

    def get_device(self, device_id: str) -> MobileDevice | None:
        with self._lock:
            device = self._devices.get(device_id)
            return None if device is None or device.revoked else device

    def device_for_token(self, token: str) -> MobileDevice | None:
        """Return the active device owning *token*.

        MAC verification must already have happened via
        ``auth.verify_token``; this binds a generic backend token to one
        registered mobile device so desktop login tokens are rejected.
        """
        payload = decode_token_payload(token)
        if payload is None:
            return None
        jti = payload.get("jti")
        if not isinstance(jti, str):
            return None
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self._lock:
            for device in self._devices.values():
                if (
                    not device.revoked
                    and device.jti == jti
                    and secrets.compare_digest(device.token_hash, digest)
                ):
                    return device
        return None

    def revoke_device(self, device_id: str) -> MobileDevice | None:
        with self._lock:
            device = self._devices.get(device_id)
            if device is None or device.revoked:
                return None
            device.revoked = True
            self._save()
            return device

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def _load(self) -> None:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        devices = raw.get("devices") if isinstance(raw, dict) else None
        if not isinstance(devices, list):
            return
        for item in devices:
            if not isinstance(item, dict):
                continue
            try:
                device = MobileDevice(
                    device_id=str(item["device_id"]),
                    name=str(item["name"]),
                    owner=str(item.get("owner", "user")),
                    mode=str(item.get("mode", "lan")),
                    token_hash=str(item["token_hash"]),
                    jti=str(item["jti"]),
                    expires_at=int(item["expires_at"]),
                    created_at=int(item.get("created_at", time.time())),
                    revoked=bool(item.get("revoked", False)),
                )
            except (KeyError, TypeError, ValueError):
                continue
            self._devices[device.device_id] = device

    def _save(self) -> None:
        payload = {
            "version": 1,
            "devices": [asdict(device) for device in self._devices.values()],
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_name(f".{self._path.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.replace(tmp, self._path)
            _chmod_best_effort(self._path, 0o600)
        except OSError:
            # Device records are a UI convenience; auth revocation lives
            # in auth.json and remains authoritative even if this write
            # fails.
            return
