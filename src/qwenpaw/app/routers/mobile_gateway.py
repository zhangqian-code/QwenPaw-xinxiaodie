# -*- coding: utf-8 -*-
"""Desktop-side management API for the mobile bridge gateway.

These endpoints run inside the main backend, which stays bound to
127.0.0.1; the WebView calls them through its normal same-origin client.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from ..auth import revoke_token_id
from ...mobile.service import MobileGatewayService
from ...mobile.store import MobileStore
from ..server_context import server_port

logger = logging.getLogger(__name__)

router = APIRouter()


class GatewayStartBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: str = Field(pattern="^(lan|public)$")


class PairBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: str = Field(pattern="^(lan|public)$")
    device_name: str = Field(default="Phone", min_length=1, max_length=64)
    ttl_seconds: int = Field(default=300, ge=30, le=900)


class PublishBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stable_url: str = Field(min_length=1, max_length=2048)


def _owner(request: Request) -> str:
    user = getattr(request.state, "user", None)
    return str(user) if user else "user"


def _service(request: Request) -> MobileGatewayService:
    existing = getattr(request.app.state, "mobile_service", None)
    if isinstance(existing, MobileGatewayService):
        return existing
    backend_port = server_port(request.app)
    if backend_port is None:
        raise HTTPException(
            status_code=503,
            detail="Backend port is not known yet; retry shortly",
        )
    service = MobileGatewayService(backend_port=backend_port)
    request.app.state.mobile_service = service
    return service


def _runtime_error(exc: Exception, code: int = 409) -> HTTPException:
    logger.warning("Mobile gateway error: %s", exc)
    return HTTPException(status_code=code, detail=str(exc))


@router.post("/mobile/gateway/start")
async def start_gateway(
    body: GatewayStartBody,
    request: Request,
) -> dict[str, Any]:
    service = _service(request)
    try:
        return await service.start(body.mode)
    except Exception as exc:
        raise _runtime_error(exc, code=502) from exc


@router.post("/mobile/gateway/stop")
async def stop_gateway(request: Request) -> dict[str, Any]:
    service = getattr(request.app.state, "mobile_service", None)
    if service is None:
        return {"running": False}
    try:
        return await service.stop()
    except Exception as exc:
        raise _runtime_error(exc) from exc


@router.get("/mobile/gateway/status")
async def gateway_status(request: Request) -> dict[str, Any]:
    service = getattr(request.app.state, "mobile_service", None)
    if service is None:
        return {"running": False}
    return service.status()


@router.post("/mobile/pair")
async def create_pairing(body: PairBody, request: Request) -> dict[str, Any]:
    service = _service(request)
    try:
        return await service.create_pairing(
            owner=_owner(request),
            mode=body.mode,
            device_name=body.device_name,
            ttl_seconds=body.ttl_seconds,
        )
    except RuntimeError as exc:
        raise _runtime_error(exc) from exc


@router.get("/mobile/pair/{sid}")
async def pairing_status(sid: str, request: Request) -> dict[str, Any]:
    service = getattr(request.app.state, "mobile_service", None)
    store: MobileStore = (
        service.store
        if service is not None
        else getattr(request.app.state, "mobile_store", MobileStore())
    )
    session = store.get_pairing(sid)
    if session is None:
        raise HTTPException(status_code=404, detail="pairing session not found")
    return {
        "session_id": session.sid,
        "mode": session.mode,
        "consumed": session.consumed,
        "expires_at": session.expires_at,
        "attempts_left": session.attempts_left,
        "scan_url": session.scan_url,
    }


@router.post("/mobile/pair/{sid}/publish")
async def publish_pairing(
    sid: str,
    body: PublishBody,
    request: Request,
) -> dict[str, Any]:
    service = _service(request)
    try:
        return service.publish_pairing(sid, body.stable_url)
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail="pairing session not found",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/mobile/devices")
async def list_devices(request: Request) -> dict[str, Any]:
    service = getattr(request.app.state, "mobile_service", None)
    if service is not None:
        devices = service.store.list_devices()
    else:
        devices = MobileStore().list_devices()
    return {"devices": devices}


@router.delete("/mobile/devices/{device_id}", status_code=204)
async def revoke_device(device_id: str, request: Request) -> None:
    service = getattr(request.app.state, "mobile_service", None)
    if service is not None:
        if not service.revoke_device(device_id):
            raise HTTPException(status_code=404, detail="device not found")
        return
    device = MobileStore().revoke_device(device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="device not found")
    revoke_token_id(device.jti, device.expires_at)


async def shutdown_mobile_gateway(app: Any) -> None:
    """Stop the gateway and tunnel during application shutdown."""
    service = getattr(app.state, "mobile_service", None)
    if isinstance(service, MobileGatewayService):
        await service.stop()


__all__ = ["router", "shutdown_mobile_gateway"]
