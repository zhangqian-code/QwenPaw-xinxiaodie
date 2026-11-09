# -*- coding: utf-8 -*-
"""P1 acceptance smoke: login -> BYOC credential -> model gateway catalog."""

import json
import sqlite3
import sys
import tempfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from qwenpaw.hub.config import (
    ControlPlaneConfig,
    ExternalRuntimeConfig,
    HubConfig,
    RegistrationConfig,
    RuntimeConfig,
)
from qwenpaw.hub.control_app import create_hub_app

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    config = HubConfig(
        control_plane=ControlPlaneConfig(
            registration=RegistrationConfig(mode="open"),
        ),
        runtime=RuntimeConfig(
            external=ExternalRuntimeConfig(
                enabled=True,
                model_base_url="http://192.168.0.25:8088",
            ),
        ),
    )
    with TestClient(
        create_hub_app(root_dir=root, hub_config=config),
    ) as client:
        # 1. First registered user becomes the administrator.
        admin = client.post(
            "/api/auth/register",
            json={"username": "admin", "password": "safe-password"},
        ).json()["token"]
        admin_headers = {"Authorization": f"Bearer {admin}"}

        # 2. Publish one managed model for members.
        connection = client.post(
            "/api/hub/admin/model-connections",
            headers=admin_headers,
            json={
                "name": "upstream",
                "base_url": "https://upstream.example.com/v1",
                "api_key": "sk-smoke",
                "quota_scope": "smoke",
            },
        )
        assert connection.status_code == 200, connection.text
        model = client.post(
            "/api/hub/admin/models",
            headers=admin_headers,
            json={
                "connection_id": connection.json()["id"],
                "upstream_model": "test-model",
                "name": "Smoke Model",
                "input_token_limit": 2000,
                "output_token_limit": 200,
                "budget_verified": True,
            },
        )
        assert model.status_code == 200, model.text

        # 3. A member registers and fetches a BYOC credential.
        member = client.post(
            "/api/auth/register",
            json={"username": "member", "password": "safe-password"},
        ).json()["token"]
        member_headers = {"Authorization": f"Bearer {member}"}
        credential = client.post(
            "/api/hub/my/model-credential",
            headers=member_headers,
        )
        assert credential.status_code == 200, credential.text
        body = credential.json()
        print("credential:", json.dumps({**body, "token": body["token"][:8] + "..."}))
        assert body["model_url"] == "http://192.168.0.25:8088"
        assert body["runtime_id"].endswith("-byoc")

        # 4. Hit the model gateway with the BYOC token.
        with sqlite3.connect(root / "control.db") as db:
            row = db.execute(
                "SELECT value_json FROM hub_settings "
                "WHERE key = 'model_listener_port'",
            ).fetchone()
        port = int(json.loads(row[0]))
        print("model listener port:", port)
        response = httpx.get(
            f"http://127.0.0.1:{port}/api/hub/model-runtime/catalog",
            headers={"Authorization": f"Bearer {body['token']}"},
            trust_env=False,
        )
        assert response.status_code == 200, response.text
        catalog = response.json()
        print("catalog models:", [item["id"] for item in catalog["models"]])
        assert len(catalog["models"]) == 1

        # 5. An invalid token must be rejected.
        bad = httpx.get(
            f"http://127.0.0.1:{port}/api/hub/model-runtime/catalog",
            headers={"Authorization": "Bearer not-a-token"},
            trust_env=False,
        )
        assert bad.status_code in {401, 403}, bad.status_code
        print("invalid token rejected:", bad.status_code)

        # 6. Rotation: a second issue kills the first token.
        second = client.post(
            "/api/hub/my/model-credential",
            headers=member_headers,
        ).json()
        assert second["token"] != body["token"]
        old = httpx.get(
            f"http://127.0.0.1:{port}/api/hub/model-runtime/catalog",
            headers={"Authorization": f"Bearer {body['token']}"},
            trust_env=False,
        )
        assert old.status_code in {401, 403}, old.status_code
        print("old token after rotation rejected:", old.status_code)

print("P1 SMOKE OK")
