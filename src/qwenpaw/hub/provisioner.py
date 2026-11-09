# -*- coding: utf-8 -*-
"""Runtime provisioner contract used by the QwenPaw Hub control plane."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
import logging

import httpx

from .models import RuntimeRecord, RuntimeState


@dataclass(frozen=True)
class RuntimeProvisionerAvailability:
    """Describe whether a provisioner can enforce its security boundary."""

    available: bool
    reason: str | None = None


@dataclass(frozen=True)
class RuntimeModelNetwork:
    """Describe one backend's host binding and runtime-visible address."""

    bind_host: str
    runtime_host: str

    def url(self, port: int) -> str:
        """Build the runtime endpoint after the listener has bound a port."""
        if not port:
            raise RuntimeError("Hub model listener is not running")
        return f"http://{self.runtime_host}:{port}"


class RuntimeProvisionerUnavailableError(RuntimeError):
    """Raised when a runtime provisioner cannot enforce safe execution."""


class RuntimeProvisioner(ABC):
    """Manage runtime lifecycle without exposing deployment internals."""

    name: str
    security_level: str

    def model_network(self) -> RuntimeModelNetwork:
        """Resolve local model access; isolated backends override this."""
        return RuntimeModelNetwork(
            bind_host="127.0.0.1",
            runtime_host="127.0.0.1",
        )

    @staticmethod
    def verify_model_connection(
        record: RuntimeRecord,
        credentials: Mapping[str, str],
    ) -> None:
        """Check model access when the runtime supports the status endpoint."""
        if not credentials.get("QWENPAW_HUB_MODEL_TOKEN"):
            return
        try:
            with httpx.Client(timeout=15, trust_env=False) as client:
                response = client.get(
                    f"http://{record.host}:{record.port}"
                    f"/api/models/hub-status",
                    headers={
                        "X-QwenPaw-Runtime-Token": credentials[
                            "QWENPAW_RUNTIME_INTERNAL_TOKEN"
                        ],
                    },
                )
                content_type = response.headers.get("content-type", "")
                if response.status_code in {404, 405} or (
                    response.is_success and "text/html" in content_type.lower()
                ):
                    logging.getLogger(__name__).info(
                        f"Runtime {record.runtime_id} has no Hub model "
                        "status endpoint; skipping the optional "
                        "legacy-image probe.",
                    )
                    return
                response.raise_for_status()
                if response.json().get("connected") is not True:
                    raise ValueError("Model connection was not verified")
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                "Runtime Hub model check returned HTTP "
                f"{exc.response.status_code}. Check runtime credentials "
                "and Hub model service configuration.",
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise RuntimeError(
                "Runtime could not reach the Hub model service. "
                "Check the runtime image and host network access.",
            ) from exc

    def configure(self, config: Mapping[str, object]) -> None:
        """Apply validated backend settings without restarting the Hub."""

    def validate_config(self, value: object) -> dict[str, object]:
        """Normalize one runtime's backend-specific configuration."""
        if value not in ({}, None):
            raise ValueError(
                f"Runtime provisioner '{self.name}' has no config",
            )
        return {}

    @abstractmethod
    def preflight(self, root_dir: Path) -> RuntimeProvisionerAvailability:
        """Probe the real runtime boundary without launching QwenPaw."""

    @abstractmethod
    def start(
        self,
        record: RuntimeRecord,
        credentials: Mapping[str, str],
    ) -> RuntimeRecord:
        """Start a runtime and return its latest state."""

    @abstractmethod
    def stop(self, record: RuntimeRecord) -> RuntimeRecord:
        """Stop a runtime and return its latest state."""

    @abstractmethod
    def status(self, record: RuntimeRecord) -> RuntimeRecord:
        """Observe a runtime without changing its desired state."""

    @abstractmethod
    def close(self) -> None:
        """Release all processes or connections owned by this provisioner."""


class ExternalRuntimeProvisioner(RuntimeProvisioner):
    """Shadow records for desktop clients that execute on user devices.

    The Hub never owns a process or data directory for these runtimes:
    the client runs locally and the Hub only serves as its model
    gateway, seat, and token-budget checkpoint. Lifecycle calls simply
    persist the desired state so the capability chain in the model
    catalog can admit or reject the client's requests.
    """

    name = "external"
    security_level = "external-client-unmanaged"

    def preflight(self, root_dir: Path) -> RuntimeProvisionerAvailability:
        """Always available: there is no server-side boundary to probe."""
        del root_dir
        return RuntimeProvisionerAvailability(available=True)

    def start(
        self,
        record: RuntimeRecord,
        credentials: Mapping[str, str],
    ) -> RuntimeRecord:
        """Mark the shadow record running without launching anything."""
        del credentials
        return replace(record, state=RuntimeState.RUNNING, pid=None)

    def stop(self, record: RuntimeRecord) -> RuntimeRecord:
        """Mark the shadow record stopped without touching a device."""
        return replace(record, state=RuntimeState.STOPPED, pid=None)

    def status(self, record: RuntimeRecord) -> RuntimeRecord:
        """Reflect the desired state: no local process can be observed."""
        if record.state == record.desired_state:
            return record
        if record.desired_state is RuntimeState.RUNNING:
            return replace(record, state=RuntimeState.RUNNING, pid=None)
        if record.desired_state is RuntimeState.STOPPED:
            return replace(record, state=RuntimeState.STOPPED, pid=None)
        return record

    @staticmethod
    def verify_model_connection(
        record: RuntimeRecord,
        credentials: Mapping[str, str],
    ) -> None:
        """The device is not hosted here; there is nothing to probe."""
        del record, credentials

    def close(self) -> None:
        """Nothing is owned, so nothing has to be released."""
