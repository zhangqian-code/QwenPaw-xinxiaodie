# -*- coding: utf-8 -*-
"""Mobile C2 entry persistence, validation, and anonymous redirects."""

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from qwenpaw.hub.auth import HubAuthService, HubUser
from qwenpaw.hub.config import ControlPlaneConfig, HubConfig
from qwenpaw.hub.control_app import create_hub_app
from qwenpaw.hub.credentials import TenantCredentialVault
from qwenpaw.hub.models import RuntimeRecord, RuntimeState
from qwenpaw.hub.provisioner import (
    RuntimeProvisioner,
    RuntimeProvisionerAvailability,
)
from qwenpaw.hub.registry import RuntimeRegistry
from qwenpaw.hub.service import RuntimeService

_ENTRY_URL = "https://abc123.trycloudflare.com/m/bridge?sid=session-1&code=pair-1"


class _UnavailableProvisioner(RuntimeProvisioner):
    """Prove that mobile entry operations never need a runtime backend."""

    name = "local"
    security_level = "test"

    def preflight(self, root_dir: Path) -> RuntimeProvisionerAvailability:
        del root_dir
        return RuntimeProvisionerAvailability(
            available=False,
            reason="not needed by mobile entry tests",
        )

    def start(
        self,
        record: RuntimeRecord,
        credentials: Mapping[str, str],
    ) -> RuntimeRecord:
        del credentials
        return replace(record, state=RuntimeState.RUNNING)

    def stop(self, record: RuntimeRecord) -> RuntimeRecord:
        return replace(record, state=RuntimeState.STOPPED)

    def status(self, record: RuntimeRecord) -> RuntimeRecord:
        return record

    def close(self) -> None:
        return None


def _client(
    tmp_path: Path,
    hub_config: HubConfig | None = None,
) -> TestClient:
    database = tmp_path / "control.db"
    registry = RuntimeRegistry(database)
    vault = TenantCredentialVault(
        database,
        tmp_path / "secrets" / ".vault_key",
    )
    service = RuntimeService(
        root_dir=tmp_path,
        registry=registry,
        provisioners={"local": _UnavailableProvisioner()},
        credential_provider=lambda _: {},
        hub_config=hub_config,
    )
    auth = HubAuthService(database, vault)
    return TestClient(create_hub_app(service, auth, hub_config=hub_config))


def _create_user(client: TestClient, username: str) -> tuple[HubUser, str]:
    auth = client.app.state.auth_service
    user = auth.create_user(username=username, password="safe-password")
    _, token = auth.authenticate(username, "safe-password")
    return user, token


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _write_entry(
    client: TestClient,
    token: str,
    entry_url: str = _ENTRY_URL,
):
    return client.post(
        "/api/hub/my/mobile-entry",
        headers=_headers(token),
        json={"entry_url": entry_url},
    )


def test_mobile_entry_requires_authentication(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        response = client.post(
            "/api/hub/my/mobile-entry",
            json={"entry_url": _ENTRY_URL},
        )

    assert response.status_code == 401


def test_mobile_entry_write_and_anonymous_redirect(tmp_path: Path) -> None:
    entry_url = (
        "https://abc123.trycloudflare.com/m/bridge?code=pair-1&sid=session-1"
    )
    with _client(tmp_path) as client:
        user, token = _create_user(client, "mobile-owner")
        written = _write_entry(client, token, entry_url)
        redirected = client.get(
            f"/m/go/{user.user_id}",
            follow_redirects=False,
        )

        assert written.status_code == 200
        assert written.json() == {
            "entry_url": entry_url,
            "stable_url": f"http://testserver/m/go/{user.user_id}",
        }
        assert redirected.status_code == 302
        assert redirected.headers["Location"] == entry_url
        assert redirected.headers["Cache-Control"] == "no-store"
        assert client.app.state.runtime_service.registry.list() == []


def test_mobile_entry_upsert_replaces_existing_pairing(tmp_path: Path) -> None:
    replacement = (
        "https://replacement.trycloudflare.com/m/bridge?sid=session-2&code=pair-2"
    )
    with _client(tmp_path) as client:
        user, token = _create_user(client, "mobile-owner")
        assert _write_entry(client, token).status_code == 200
        assert _write_entry(client, token, replacement).status_code == 200

        redirected = client.get(
            f"/m/go/{user.user_id}",
            follow_redirects=False,
        )
        stored = client.app.state.mobile_entries.get(
            resource_type="user",
            resource_id=user.user_id,
            namespace="qwenpaw.mobile",
            key="c2_entry",
        )

        assert redirected.status_code == 302
        assert redirected.headers["Location"] == replacement
        assert stored["revision"] == 2


def test_mobile_entries_are_isolated_between_users(tmp_path: Path) -> None:
    second_url = (
        "https://second-user.trycloudflare.com/m/bridge?sid=session-2&code=pair-2"
    )
    with _client(tmp_path) as client:
        first, first_token = _create_user(client, "first-user")
        second, second_token = _create_user(client, "second-user")
        assert _write_entry(client, first_token).status_code == 200
        assert _write_entry(client, second_token, second_url).status_code == 200

        first_response = client.get(
            f"/m/go/{first.user_id}",
            follow_redirects=False,
        )
        second_response = client.get(
            f"/m/go/{second.user_id}",
            follow_redirects=False,
        )

        assert first_response.headers["Location"] == _ENTRY_URL
        assert second_response.headers["Location"] == second_url


@pytest.mark.parametrize(
    "entry_url",
    [
        "http://abc123.trycloudflare.com/m/bridge?sid=session&code=pair",
        "https://trycloudflare.com/m/bridge?sid=session&code=pair",
        "https://.trycloudflare.com/m/bridge?sid=session&code=pair",
        "https://eviltrycloudflare.com/m/bridge?sid=session&code=pair",
        "https://abc123.trycloudflare.com.evil.test/m/bridge?sid=session&code=pair",
        "https://user:pass@abc123.trycloudflare.com/m/bridge?sid=session&code=pair",
        "https://abc123.trycloudflare.com:443/m/bridge?sid=session&code=pair",
        "https://abc123.trycloudflare.com/m/bridge?sid=session&code=pair#fragment",
        "https://abc123.trycloudflare.com/m/other?sid=session&code=pair",
        "https://abc123.trycloudflare.com/m/bridge/?sid=session&code=pair",
        "https://abc123.trycloudflare.com/m/bridge?sid=session",
        "https://abc123.trycloudflare.com/m/bridge?sid=session&code=",
        "https://abc123.trycloudflare.com/m/bridge?sid=&code=pair",
        "https://abc123.trycloudflare.com/m/bridge?sid=one&sid=two&code=pair",
        "https://abc123.trycloudflare.com/m/bridge?sid=session&code=pair&extra=x",
        "https://abc123.trycloudflare.com/m/bridge?sid=session&token=pair",
        "https://abc123.trycloudflare.com/m/bridge?sid=session&code=pair\n",
    ],
)
def test_mobile_entry_rejects_invalid_pairing_urls(
    tmp_path: Path,
    entry_url: str,
) -> None:
    with _client(tmp_path) as client:
        _, token = _create_user(client, "mobile-owner")
        response = _write_entry(client, token, entry_url)

        assert response.status_code == 422


def test_mobile_entry_body_is_strict_and_length_limited(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        _, token = _create_user(client, "mobile-owner")
        extra = client.post(
            "/api/hub/my/mobile-entry",
            headers=_headers(token),
            json={"entry_url": _ENTRY_URL, "unexpected": True},
        )
        too_long = _write_entry(
            client,
            token,
            _ENTRY_URL + "?" + "x" * 2048,
        )

        assert extra.status_code == 422
        assert too_long.status_code == 422


def test_mobile_entry_returns_404_for_missing_disabled_or_unknown_user(
    tmp_path: Path,
) -> None:
    with _client(tmp_path) as client:
        user, token = _create_user(client, "mobile-owner")
        missing_entry = client.get(f"/m/go/{user.user_id}")
        unknown_user = client.get("/m/go/does-not-exist")

        assert _write_entry(client, token).status_code == 200
        client.app.state.auth_service.update_user(user.user_id, disabled=True)
        disabled_user = client.get(f"/m/go/{user.user_id}")

        assert missing_entry.status_code == 404
        assert unknown_user.status_code == 404
        assert disabled_user.status_code == 404


def test_mobile_entry_delete_removes_stable_redirect(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        user, token = _create_user(client, "mobile-owner")
        assert _write_entry(client, token).status_code == 200
        assert client.get(
            f"/m/go/{user.user_id}",
            follow_redirects=False,
        ).status_code == 302

        cleared = client.delete(
            "/api/hub/my/mobile-entry",
            headers=_headers(token),
        )

        assert cleared.status_code == 204
        assert client.get(
            f"/m/go/{user.user_id}",
            follow_redirects=False,
        ).status_code == 404


def test_mobile_entry_delete_requires_authentication(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        response = client.delete("/api/hub/my/mobile-entry")

    assert response.status_code == 401


def test_mobile_entry_persists_across_app_restarts(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        user, token = _create_user(client, "mobile-owner")
        assert _write_entry(client, token).status_code == 200

    with _client(tmp_path) as restarted:
        response = restarted.get(
            f"/m/go/{user.user_id}",
            follow_redirects=False,
        )

        assert response.status_code == 302
        assert response.headers["Location"] == _ENTRY_URL
        assert response.headers["Cache-Control"] == "no-store"


def test_configured_public_origin_ignores_host_header(tmp_path: Path) -> None:
    config = HubConfig(
        control_plane=ControlPlaneConfig(
            public_base_url="https://hub.xzkingdee.com/proxy/",
        ),
    )
    with _client(tmp_path, hub_config=config) as client:
        user, token = _create_user(client, "mobile-owner")
        response = client.post(
            "/api/hub/my/mobile-entry",
            headers={
                **_headers(token),
                "Host": "attacker.example",
            },
            json={"entry_url": _ENTRY_URL},
        )

        assert response.status_code == 200
        assert response.json()["stable_url"] == (
            f"https://hub.xzkingdee.com/m/go/{user.user_id}"
        )


def test_mobile_entry_does_not_create_or_start_runtime(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        user, token = _create_user(client, "mobile-owner")
        service = client.app.state.runtime_service

        def unexpected_create(*args, **kwargs):
            raise AssertionError("mobile entry must not create a runtime")

        service.create = unexpected_create
        assert _write_entry(client, token).status_code == 200
        assert client.get(
            f"/m/go/{user.user_id}",
            follow_redirects=False,
        ).status_code == 302
        assert service.registry.list() == []
