"""Conversation totals use ledger amounts and authenticated ownership."""

import pytest
import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.datastructures import Headers

from qwenpaw.hub.model_service.storage import GovernanceStore
from qwenpaw.hub.model_service.conversation_usage import (
    conversation_usage,
    read_attribution,
)


def test_owner_root_child_and_cross_month_totals(tmp_path):
    store = GovernanceStore(tmp_path / "control.db")
    rows = [
        ("first", "a", "parent", "turn", "parent", "turn", "2026-11", 12500),
        ("child", "a", "child", "child-turn", "parent", "turn", "2026-12", 3400),
        ("private", "b", "parent", "turn", "parent", "turn", "2026-11", 900000),
    ]
    with store.connect() as db:
        for identity, user, conversation, turn, root, root_turn, period, amount in rows:
            db.execute(
                "INSERT INTO hub_model_requests "
                "(id,user_id,runtime_id,model_id,connection_id,revision,period,"
                "reserved,charged,actual,status,created_at,credit_rate,"
                "charged_credit_micros,conversation_key,turn_id,"
                "root_conversation_key,root_turn_id) "
                "VALUES(?,?, 'r','m','c',1,?,0,?,10,'settled','2026-11-01',125,"
                "?,?,?,?,?)",
                (
                    identity,
                    user,
                    period,
                    amount,
                    amount,
                    conversation,
                    turn,
                    root,
                    root_turn,
                ),
            )
    summary = conversation_usage(store, "a", "parent", "turn")
    assert summary["credits"]["charged"] == "0.0159"
    assert summary["requests"] == 2
    assert summary["periods"] == ["2026-11", "2026-12"]
    assert {row["request_id"] for row in summary["details"]} == {"first", "child"}
    direct = conversation_usage(store, "a", "child", "child-turn", False)
    assert direct["credits"]["charged"] == "0.0034"
    assert conversation_usage(store, "other", "parent")["requests"] == 0


def test_header_validation_preserves_old_clients():
    assert read_attribution(Headers()) == {}
    scope = read_attribution(
        Headers(
            {
                "X-QwenPaw-Conversation": "conversation",
                "X-QwenPaw-Turn": "turn",
            }
        )
    )
    assert scope["root_turn_id"] == "turn"
    assert scope["root_conversation_key"] == "conversation"
    with pytest.raises(HTTPException) as error:
        read_attribution(Headers({"X-QwenPaw-Conversation": "../invalid"}))
    assert error.value.status_code == 422


def test_gateway_settlement_is_visible_only_to_its_member(tmp_path):
    from qwenpaw.hub.config import HubConfig
    from qwenpaw.hub.control_app import create_hub_app

    def upstream(request):
        assert "x-qwenpaw-turn" not in request.headers
        return httpx.Response(
            200,
            json={
                "id": "fixture",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "ok"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 999,
                    "completion_tokens": 1,
                    "total_tokens": 1000,
                },
            },
        )

    app = create_hub_app(
        root_dir=tmp_path,
        hub_config=HubConfig.model_validate(
            {
                "runtime": {
                    "external": {
                        "enabled": True,
                        "model_base_url": "http://127.0.0.1:18089",
                    }
                },
            }
        ),
        model_transport=httpx.MockTransport(upstream),
    )
    auth = app.state.auth_service
    auth.initialize_admin("owner", "test-password")
    auth.create_user(username="member", password="test-password")
    with TestClient(app) as client:

        def login(name):
            response = client.post(
                "/api/auth/login",
                json={
                    "username": name,
                    "password": "test-password",
                },
            )
            assert response.status_code == 200
            return {"Authorization": "Bearer " + response.json()["token"]}

        owner = login("owner")
        member = login("member")
        base = "/api/hub"
        connection = client.post(
            base + "/admin/model-connections",
            headers=owner,
            json={
                "name": "fixture",
                "base_url": "https://fixture.invalid/v1",
                "api_key": "fake-fixture-key",
                "quota_scope": "fixture",
            },
        )
        assert connection.status_code == 200
        model = client.post(
            base + "/admin/models",
            headers=owner,
            json={
                "connection_id": connection.json()["id"],
                "upstream_model": "fixture",
                "name": "Fixture model",
                "input_token_limit": 1000,
                "output_token_limit": 10,
                "budget_verified": True,
                "credit_multiplier": "1.25",
            },
        )
        assert model.status_code == 200
        policy = client.get(base + "/admin/model-policy", headers=owner).json()
        response = client.put(
            base + "/admin/model-policy",
            headers=owner,
            json={
                **policy,
                "credit_multipliers_enabled": True,
            },
        )
        assert response.status_code == 200
        credential = client.post(base + "/my/model-credential", headers=member)
        assert credential.status_code == 200
        gateway = "http://127.0.0.1:" + str(app.state.model_listener.port)
        with httpx.Client(trust_env=False, timeout=10) as runtime:
            response = runtime.post(
                gateway + base + "/model-runtime/v1/chat/completions",
                headers={
                    "Authorization": "Bearer " + credential.json()["token"],
                    "X-QwenPaw-Conversation": "conversation",
                    "X-QwenPaw-Turn": "turn",
                    "X-QwenPaw-Call": "call",
                },
                json={
                    "model": model.json()["id"],
                    "max_tokens": 1,
                    "messages": [{"role": "user", "content": "fixture"}],
                },
            )
        assert response.status_code == 200
        summary = client.get(
            base + "/me/usage/turns",
            headers=member,
            params={
                "conversation_key": "conversation",
                "turn_id": "turn",
            },
        )
        assert summary.status_code == 200
        assert summary.json()["credits"]["charged"] == "0.00125"
        assert (
            summary.json()["details"][0]["request_id"]
            == response.headers["X-Request-ID"]
        )
        assert summary.json()["details"][0]["call_id"] == "call"
        other = client.get(
            base + "/me/usage/turns",
            headers=owner,
            params={
                "conversation_key": "conversation",
                "turn_id": "turn",
            },
        )
        assert other.json()["requests"] == 0
        assert (
            client.get(
                base + "/me/usage/conversations",
                params={
                    "conversation_key": "conversation",
                },
            ).status_code
            == 401
        )
