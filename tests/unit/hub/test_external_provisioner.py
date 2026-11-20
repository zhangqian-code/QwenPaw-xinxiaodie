# -*- coding: utf-8 -*-
"""External (BYOC desktop client) runtime behavior for QwenPaw Hub."""

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from qwenpaw.hub.auth import HubAuthService
from qwenpaw.hub.config import ExternalRuntimeConfig, HubConfig, RuntimeConfig
from qwenpaw.hub.control_app import create_hub_app
from qwenpaw.hub.credentials import TenantCredentialVault
from qwenpaw.hub.model_service.api_models import ConnectionBody, ModelBody
from qwenpaw.hub.model_service.budget import TokenBudgetService
from qwenpaw.hub.model_service.catalog import ModelCatalog
from qwenpaw.hub.model_service.storage import GovernanceStore
from qwenpaw.hub.models import RuntimeSpec, RuntimeState
from qwenpaw.hub.provisioner import (
    ExternalRuntimeProvisioner,
    RuntimeProvisioner,
    RuntimeProvisionerAvailability,
)
from qwenpaw.hub.registry import RuntimeRegistry
from qwenpaw.hub.service import RuntimeService

_EXTERNAL_URL = "https://models.example.com/hub"
_LAN_URL = "http://192.168.0.25:8088"


class _FakeProvisioner(RuntimeProvisioner):
    """Minimal local stand-in with the base provider contract."""

    name = "local"
    security_level = "test"

    def preflight(self, root_dir: Path) -> RuntimeProvisionerAvailability:
        del root_dir
        return RuntimeProvisionerAvailability(available=True)

    def start(self, record, credentials):
        del credentials
        return replace(record, state=RuntimeState.RUNNING, pid=100)

    def stop(self, record):
        return replace(record, state=RuntimeState.STOPPED, pid=None)

    def status(self, record):
        return record

    def close(self) -> None:
        return None


def _external_config(url: str = _EXTERNAL_URL) -> HubConfig:
    return HubConfig(
        runtime=RuntimeConfig(
            external=ExternalRuntimeConfig(
                enabled=True,
                model_base_url=url,
            ),
        ),
    )


def _service(
    tmp_path: Path,
    config: HubConfig | None = None,
) -> RuntimeService:
    return RuntimeService(
        root_dir=tmp_path,
        registry=RuntimeRegistry(tmp_path / "control.db"),
        provisioners={
            "local": _FakeProvisioner(),
            "external": ExternalRuntimeProvisioner(),
        },
        credential_provider=lambda _: {},
        hub_config=config or _external_config(),
    )


def _external_spec(
    runtime_id: str = "desktop-byoc",
    tenant_id: str = "tenant-a",
) -> RuntimeSpec:
    return RuntimeSpec(
        runtime_id=runtime_id,
        tenant_id=tenant_id,
        owner_user_id=tenant_id,
        provisioner="external",
    )


def _server_spec(
    runtime_id: str = "server-runtime",
    tenant_id: str = "tenant-a",
) -> RuntimeSpec:
    return RuntimeSpec(
        runtime_id=runtime_id,
        tenant_id=tenant_id,
        owner_user_id=tenant_id,
    )


# ---------------------------------------------------------------------------
# Part A: service-level lifecycle and admission policy
# ---------------------------------------------------------------------------


def test_external_runtime_lifecycle_has_no_process_or_directories(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    record = service.create(_external_spec())

    runtime_root = tmp_path / "runtimes" / "desktop-byoc"
    assert not runtime_root.exists(), "external runtimes must not create data"
    assert record.provisioner == "external"
    assert record.state is RuntimeState.CREATED

    started = service.start(record.runtime_id)
    assert started.state is RuntimeState.RUNNING
    assert started.desired_state is RuntimeState.RUNNING
    assert started.pid is None, "no process is ever launched"
    assert not runtime_root.exists()

    stopped = service.stop(record.runtime_id)
    assert stopped.state is RuntimeState.STOPPED
    assert stopped.desired_state is RuntimeState.STOPPED
    assert not runtime_root.exists()

    # A stopped shadow record must no longer authenticate model requests.
    observed = service.status(record.runtime_id)
    assert observed.state is RuntimeState.STOPPED


def test_tenant_can_combine_one_server_and_one_external_runtime(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    assert service.create(_external_spec()).provisioner == "external"
    assert service.create(_server_spec()).provisioner == "local"

    with pytest.raises(ValueError, match="already has a runtime"):
        service.create(
            _external_spec(runtime_id="desktop-byoc-2"),
        )


def test_external_then_server_order_is_also_allowed(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.create(_external_spec())
    record = service.create(_server_spec())

    assert record.provisioner == "local"
    with pytest.raises(ValueError, match="already has a runtime"):
        service.create(_server_spec(runtime_id="server-runtime-2"))


def test_external_runtime_requires_enabled_configuration(tmp_path: Path) -> None:
    service = _service(tmp_path, config=HubConfig())

    with pytest.raises(ValueError, match="disabled by the administrator"):
        service.create(_external_spec())


def test_restart_keeps_external_runtime_external(tmp_path: Path) -> None:
    service = _service(tmp_path)
    record = service.create(_external_spec())
    service.start(record.runtime_id)

    restarted = service.restart(record.runtime_id)

    assert restarted.provisioner == "external"
    assert restarted.state is RuntimeState.RUNNING


def test_external_runtime_ignores_server_capacity_limit(tmp_path: Path) -> None:
    from qwenpaw.hub.config import RuntimeCapacityConfig

    service = RuntimeService(
        root_dir=tmp_path,
        registry=RuntimeRegistry(tmp_path / "control.db"),
        provisioners={
            "local": _FakeProvisioner(),
            "external": ExternalRuntimeProvisioner(),
        },
        credential_provider=lambda _: {},
        hub_config=HubConfig(
            runtime=RuntimeConfig(
                external=ExternalRuntimeConfig(
                    enabled=True,
                    model_base_url=_EXTERNAL_URL,
                ),
            ),
            capacity=RuntimeCapacityConfig(max_running_runtimes=0),
        ),
    )
    record = service.create(_external_spec())
    assert service.start(record.runtime_id).state is RuntimeState.RUNNING

    server = service.create(_server_spec())
    with pytest.raises(ValueError, match="running runtime limit"):
        service.start(server.runtime_id)


# ---------------------------------------------------------------------------
# Part B: model gateway admission through the external identity chain
# ---------------------------------------------------------------------------


def _gateway_fixture(
    tmp_path: Path,
):
    """Build a service, user, running external runtime, and catalog."""
    service = _service(tmp_path)
    database = tmp_path / "control.db"
    vault = TenantCredentialVault(
        database,
        tmp_path / "secrets" / ".vault_key",
    )
    auth = HubAuthService(database, vault)
    user = auth.create_user(username="member", password="safe-password")
    record = service.create(
        RuntimeSpec(
            runtime_id=f"{user.user_id[:24]}-byoc",
            tenant_id=f"personal-{user.user_id}",
            owner_user_id=user.user_id,
            provisioner="external",
        ),
    )
    service.start(record.runtime_id)

    catalog = ModelCatalog(GovernanceStore(database), vault)
    connection = catalog.save_connection(
        ConnectionBody(
            name="upstream",
            base_url="https://upstream.example.com/v1",
            api_key="sk-test",
            quota_scope="test",
        ),
    )
    model = catalog.save_model(
        ModelBody(
            connection_id=connection["id"],
            upstream_model="test-model",
            name="Test Model",
            input_token_limit=2000,
            output_token_limit=200,
            budget_verified=True,
        ),
    )
    return service, auth, user, record, catalog, model["id"]


def test_external_identity_passes_budget_admission(tmp_path: Path) -> None:
    service, _, user, record, catalog, model_id = _gateway_fixture(tmp_path)
    token = catalog.issue_token(record)
    identity = catalog.authenticate(token)

    assert identity["runtime_id"] == record.runtime_id
    assert identity["user_id"] == user.user_id

    budgets = TokenBudgetService(GovernanceStore(tmp_path / "control.db"))
    request_id, _, _, _ = budgets.reserve(identity, model_id, catalog, None)

    with GovernanceStore(tmp_path / "control.db").connect() as db:
        row = db.execute(
            "SELECT user_id, runtime_id, status FROM hub_model_requests "
            "WHERE id = ?",
            (request_id,),
        ).fetchone()
    assert row["user_id"] == user.user_id
    assert row["runtime_id"] == record.runtime_id
    assert row["status"] == "reserved"


def test_stopped_external_runtime_loses_gateway_access(
    tmp_path: Path,
) -> None:
    service, _, _, record, catalog, _ = _gateway_fixture(tmp_path)
    token = catalog.issue_token(record)
    catalog.authenticate(token)

    service.stop(record.runtime_id)

    with pytest.raises(PermissionError, match="Invalid model runtime"):
        catalog.authenticate(token)


def test_disabled_user_token_is_rejected_by_authenticate(tmp_path: Path) -> None:
    service, auth, user, record, catalog, _ = _gateway_fixture(tmp_path)
    token = catalog.issue_token(record)

    auth.update_user(user.user_id, disabled=True, actor_user_id="other")

    with pytest.raises(PermissionError, match="Invalid model runtime"):
        catalog.authenticate(token)


# ---------------------------------------------------------------------------
# Part C: self-service credential endpoint
# ---------------------------------------------------------------------------


def _app_client(
    tmp_path: Path,
    config: HubConfig,
):
    database = tmp_path / "control.db"
    vault = TenantCredentialVault(
        database,
        tmp_path / "secrets" / ".vault_key",
    )
    service = RuntimeService(
        root_dir=tmp_path,
        registry=RuntimeRegistry(database),
        provisioners={
            "local": _FakeProvisioner(),
            "external": ExternalRuntimeProvisioner(),
        },
        credential_provider=lambda _: {},
        hub_config=config,
    )
    auth = HubAuthService(database, vault)
    return TestClient(create_hub_app(service, auth, hub_config=config))


def test_model_credential_endpoint_requires_authentication(
    tmp_path: Path,
) -> None:
    with _app_client(tmp_path, _external_config()) as client:
        response = client.post("/api/hub/my/model-credential")

    assert response.status_code == 401


def test_model_credential_endpoint_disabled_returns_503(tmp_path: Path) -> None:
    with _app_client(tmp_path, HubConfig()) as client:
        client.post(
            "/api/auth/register",
            json={"username": "member", "password": "safe-password"},
        )
        login = client.post(
            "/api/auth/login",
            json={"username": "member", "password": "safe-password"},
        )
        token = login.json()["token"]
        response = client.post(
            "/api/hub/my/model-credential",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 503


def test_model_credential_endpoint_issues_and_rotates(tmp_path: Path) -> None:
    config = _external_config(url=_LAN_URL)
    with _app_client(tmp_path, config) as client:
        client.post(
            "/api/auth/register",
            json={"username": "member", "password": "safe-password"},
        )
        login = client.post(
            "/api/auth/login",
            json={"username": "member", "password": "safe-password"},
        )
        token = login.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        first = client.post("/api/hub/my/model-credential", headers=headers)
        assert first.status_code == 200
        body = first.json()
        assert body["model_url"] == _LAN_URL
        assert body["token"]
        expected_runtime = f"{body['runtime_id']}"
        assert expected_runtime.endswith("-byoc")

        # The shadow runtime is running, so the token authenticates.
        catalog = ModelCatalog(
            GovernanceStore(tmp_path / "control.db"),
            TenantCredentialVault(
                tmp_path / "control.db",
                tmp_path / "secrets" / ".vault_key",
            ),
        )
        identity = catalog.authenticate(body["token"])
        assert identity["runtime_id"] == body["runtime_id"]

        # A second call rotates the credential: the old token dies.
        second = client.post(
            "/api/hub/my/model-credential",
            headers=headers,
        )
        assert second.status_code == 200
        assert second.json()["token"] != body["token"]
        assert second.json()["runtime_id"] == body["runtime_id"]

        with pytest.raises(PermissionError):
            catalog.authenticate(body["token"])
        catalog.authenticate(second.json()["token"])

        # A repeated call must not create a second external runtime.
        runtimes = client.get("/api/hub/runtimes", headers=headers).json()
        external = [
            item
            for item in runtimes["items"]
            if item["provisioner"] == "external"
        ]
        assert len(external) == 1


# ---------------------------------------------------------------------------
# Part D: configuration validation
# ---------------------------------------------------------------------------


def test_external_config_requires_base_url_when_enabled() -> None:
    with pytest.raises(ValueError, match="model_base_url is required"):
        ExternalRuntimeConfig(enabled=True)


@pytest.mark.parametrize(
    "url",
    [
        "http://models.example.com",
        "ftp://192.168.0.25:8088",
        "https://user:pass@models.example.com",
        "https://models.example.com?x=1",
        "not-a-url",
    ],
)
def test_external_config_rejects_invalid_base_urls(url: str) -> None:
    with pytest.raises(ValueError):
        ExternalRuntimeConfig(enabled=True, model_base_url=url)


@pytest.mark.parametrize(
    "url",
    [
        "https://models.example.com",
        "https://models.example.com/hub/",
        _LAN_URL,
        "http://127.0.0.1:8088",
        "http://localhost:8088",
    ],
)
def test_external_config_accepts_and_normalizes_base_urls(url: str) -> None:
    config = ExternalRuntimeConfig(enabled=True, model_base_url=url)

    assert config.model_base_url == url.rstrip("/")
    assert not config.model_base_url.endswith("/")


def test_disabled_external_config_allows_unset_base_url() -> None:
    config = ExternalRuntimeConfig(enabled=False)

    assert config.model_base_url is None
    assert HubConfig().runtime.external.enabled is False


def test_weighted_budget_serializes_reserves_and_keeps_rate_snapshot(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from qwenpaw.hub.model_service.api_models import BudgetBody, PolicyBody
    from qwenpaw.hub.model_service.budget import BudgetExceededError

    _, _, user, runtime, catalog, model_id = _gateway_fixture(tmp_path)
    identity = catalog.authenticate(catalog.issue_token(runtime))
    budgets = TokenBudgetService(catalog.store)

    def change_rate(rate):
        model = catalog.admin_models()[0]
        model["credit_multiplier"] = rate
        model.pop("id")
        catalog.save_model(ModelBody.model_validate(model), model_id)

    change_rate("1.25")
    policy = catalog.store.settings()
    catalog.save_policy(
        PolicyBody(**policy | {"credit_multipliers_enabled": True})
    )
    # Rate 1.25, input 2,000 and output 200 reserve exactly 2,750 units.
    budgets.set_limit(user.user_id, BudgetBody(monthly_credits="0.00275"))
    budgets.set_limit("organization", BudgetBody(monthly_credits="0.00275"))
    start = Barrier(2)

    def attempt():
        start.wait(timeout=5)
        try:
            return budgets.reserve(identity, model_id, catalog, None)[0]
        except BudgetExceededError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(attempt) for _ in range(2)]
        requests = [future.result(timeout=8) for future in futures]
    (request_id,) = [value for value in requests if value is not None]
    assert (
        budgets.summary(user.user_id)["member"]["credits"]["remaining"] == "0"
    )

    budgets.dispatch(request_id, 30)
    change_rate("2")
    budgets.settle(request_id, 1001)
    budgets.settle(request_id, 50)
    summary = budgets.summary(user.user_id)["member"]
    assert summary["actual"] == 1001
    assert summary["credits"] == {
        "limit": "0.00275",
        "charged": "0.001252",
        "reserved": "0",
        "remaining": "0.001498",
        "conservative": "0",
    }
    # New rate makes the same request exceed both budgets.
    with pytest.raises(BudgetExceededError):
        budgets.reserve(identity, model_id, catalog, None)

    with catalog.store.connect() as db:
        row = db.execute("SELECT * FROM hub_model_requests").fetchone()
    assert row["credit_rate"] == 125
    assert row["reserved"] == 2200
    assert row["charged"] == 1001
    assert row["charged_credit_micros"] == 1252
