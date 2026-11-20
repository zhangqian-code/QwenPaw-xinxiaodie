"""Persisted turns retain origin and avoid replayed or cross-user totals."""

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from agentscope.model import ChatModelBase
import pytest

from qwenpaw.token_usage.conversation_store import ConversationUsageStore
from qwenpaw.providers.adapters.request_context import (
    current_usage_scope,
    model_session,
    usage_call,
    usage_headers,
)


def test_submission_replay_and_active_concurrent_turns(tmp_path):
    store = ConversationUsageStore(tmp_path / "usage.db")
    with ThreadPoolExecutor(max_workers=4) as pool:
        scopes = list(
            pool.map(
                lambda _: store.begin_turn("a", "s", "u", "console", "submission"),
                range(8),
            )
        )
    assert len({scope["turn_id"] for scope in scopes}) == 1
    second = store.begin_turn("a", "s", "u", "console", "regenerate")
    assert second["turn_id"] != scopes[0]["turn_id"]
    restored = ConversationUsageStore(store.path)
    assert restored.instance_id == store.instance_id
    assert len(restored.summary("a", "s", "u", "console")["turns"]) == 2


def test_mixed_models_child_usage_and_repeated_completion(tmp_path):
    store = ConversationUsageStore(tmp_path / "usage.db")
    parent = store.begin_turn("a", "parent", "u", "console")
    hub = store.begin_call(
        parent,
        "hub-managed",
        "org-model",
        {
            "hub_id": "h",
            "user_id": "member",
        },
    )
    child = store.begin_turn("b", "child", "u", "console", parent=parent)
    own = store.begin_call(child, "custom", "own-model")
    usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    store.finish_call(hub["call_id"], usage, "completed")
    store.finish_call(own["call_id"], usage, "completed")
    store.finish_call(own["call_id"], {"total_tokens": 9000}, "completed")
    store.finish_turn(parent["turn_id"], "completed")
    summary = store.summary("a", "parent", "u", "console")
    assert len(summary["calls"]) == 2
    assert summary["running_turns"] == 1
    assert {group["total_tokens"] for group in summary["groups"]} == {"15"}
    assert {group["source"] for group in summary["groups"]} == {
        "hub",
        "self_configured",
    }
    assert summary["hub_bindings"] == [{"hub_id": "h", "user_id": "member"}]
    child_summary = store.summary("b", "child", "u", "console", child["turn_id"])
    assert child_summary["is_child"]
    assert len(child_summary["calls"]) == 1
    assert store.summary("a", "parent", "other", "console")["calls"] == []


def test_unknown_usage_and_zero_have_different_coverage(tmp_path):
    store = ConversationUsageStore(tmp_path / "usage.db")
    scope = store.begin_turn("a", "s", "u", "console")
    known = store.begin_call(scope, "custom", "m")
    store.finish_call(known["call_id"], {"total_tokens": 0}, "completed")
    assert store.summary("a", "s", "u", "console")["coverage"] == "complete"
    unknown = store.begin_call(scope, "custom", "m")
    store.finish_call(unknown["call_id"], None, "failed")
    summary = store.summary("a", "s", "u", "console")
    assert summary["coverage"] == "partial"
    assert summary["groups"][0]["missing_usage"] == 1


def test_large_token_counts_are_projected_as_decimal_strings(tmp_path):
    store = ConversationUsageStore(tmp_path / "usage.db")
    scope = store.begin_turn("a", "s", "u", "console")
    call = store.begin_call(scope, "custom", "m")
    amount = 2**53 + 1
    store.finish_call(call["call_id"], {"total_tokens": amount}, "completed")
    summary = store.summary("a", "s", "u", "console")
    assert summary["calls"][0]["usage"]["total_tokens"] == str(amount)
    assert summary["groups"][0]["total_tokens"] == str(amount)


def test_scope_is_restored_between_model_calls():
    scope = {"turn_id": "t", "conversation_key": "c", "root_turn_id": "t"}
    assert current_usage_scope() is None
    with model_session({"usage_scope": scope}, "fallback"):
        with usage_call({**scope, "call_id": "one"}):
            assert usage_headers()["X-QwenPaw-Call"] == "one"
        with usage_call({**scope, "call_id": "two"}):
            assert usage_headers()["X-QwenPaw-Call"] == "two"
        assert "X-QwenPaw-Call" not in usage_headers()
    assert current_usage_scope() is None


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True])
async def test_tool_loop_persists_individual_calls_without_session_accumulation(
    tmp_path, monkeypatch, streaming,
):
    from qwenpaw.app.agent_context import scoped_session_id
    from qwenpaw.token_usage import model_wrapper

    store = ConversationUsageStore(tmp_path / "usage.db")
    monkeypatch.setattr(model_wrapper, "usage_store", lambda: store)
    monkeypatch.setattr(
        model_wrapper, "get_token_usage_manager",
        lambda: SimpleNamespace(enqueue=lambda event: None),
    )
    amounts = iter([(10, 5), (20, 7), (30, 9)])

    class Model:
        credential = None
        model = "tool-loop"
        parameters = ChatModelBase.Parameters()
        stream = streaming
        context_size = 4096
        formatter = None

        async def __call__(self, **kwargs):
            prompt, completion = next(amounts)
            response = SimpleNamespace(
                is_last=True,
                usage=SimpleNamespace(input_tokens=prompt, output_tokens=completion),
            )
            if not streaming:
                return response

            async def chunks():
                yield response

            return chunks()

    session = "tool-loop-" + str(streaming)
    scope = store.begin_turn("a", session, "u", "console")
    wrapper = model_wrapper.TokenRecordingModelWrapper("custom", Model())
    with scoped_session_id(session), model_session({"usage_scope": scope}, session):
        for _ in range(3):
            response = await wrapper([])
            if streaming:
                async for _ in response:
                    pass
    cumulative = wrapper.pop_usage_for_session(session)
    assert cumulative["total_tokens"] == 81
    assert cumulative["last_prompt_tokens"] == 30
    summary = store.summary("a", session, "u", "console")
    assert [c["usage"]["total_tokens"] for c in summary["calls"]] == ["15", "27", "39"]
    assert summary["groups"][0]["total_tokens"] == "81"


@pytest.mark.asyncio
async def test_channel_wrapper_and_sse_share_the_durable_turn(tmp_path, monkeypatch):
    from qwenpaw.app.channels.base import BaseChannel
    from qwenpaw.schemas import AgentRequest
    from qwenpaw.token_usage import conversation_store, model_wrapper

    store = ConversationUsageStore(tmp_path / "usage.db")
    monkeypatch.setattr(conversation_store, "usage_store", lambda: store)
    monkeypatch.setattr(model_wrapper, "usage_store", lambda: store)
    monkeypatch.setattr(
        model_wrapper,
        "get_token_usage_manager",
        lambda: SimpleNamespace(enqueue=lambda event: None),
    )

    class Model:
        credential = None
        model = "own-model"
        parameters = ChatModelBase.Parameters()
        stream = False
        context_size = 4096
        formatter = None

        async def __call__(self, **kwargs):
            assert usage_headers()["X-QwenPaw-Turn"] == scope["turn_id"]
            assert usage_headers()["X-QwenPaw-Call"]
            return SimpleNamespace(
                usage=SimpleNamespace(
                    input_tokens=10,
                    output_tokens=5,
                )
            )

    channel = BaseChannel(process=None)
    channel.channel = "console"
    channel._workspace = SimpleNamespace(
        agent_id="a",
        workspace_dir=tmp_path,
        session=None,
    )
    request = AgentRequest(
        session_id="session",
        user_id="user",
        channel="console",
        request_context={"usage_submission_id": "submission"},
    )
    await channel._start_conversation_usage(request, "session")
    scope = request.request_context["usage_scope"]
    wrapper = model_wrapper.TokenRecordingModelWrapper("custom", Model())
    with model_session(request.request_context, "fallback"):
        await wrapper([])
    events = await channel._commit_turn_usage(request, "session")
    assert len(events) == 1
    import json

    event = json.loads(events[0].removeprefix("data: "))
    accounting = event["usage"]["accounting"]
    assert accounting["turn_id"] == scope["turn_id"]
    assert accounting["running_turns"] == 0
    assert accounting["groups"][0]["total_tokens"] == "15"
    assert accounting["calls"][0]["source"] == "self_configured"


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["hub", "self_configured"])
@pytest.mark.parametrize("outcome", ["completed", "failed", "cancelled"])
async def test_console_executor_records_actual_app_turn(
    tmp_path,
    monkeypatch,
    source,
    outcome,
):
    import asyncio
    import json
    from qwenpaw.app.channels.console.channel import ConsoleChannel
    from qwenpaw.schemas import Event, Message, RunStatus, TextContent
    from qwenpaw.token_usage import conversation_store, model_wrapper

    store = ConversationUsageStore(tmp_path / "usage.db")
    monkeypatch.setattr(conversation_store, "usage_store", lambda: store)
    monkeypatch.setattr(model_wrapper, "usage_store", lambda: store)
    monkeypatch.setattr(
        model_wrapper,
        "get_token_usage_manager",
        lambda: SimpleNamespace(enqueue=lambda event: None),
    )

    class Model:
        credential = None
        model = "fixture"
        parameters = ChatModelBase.Parameters()
        stream = False
        context_size = 4096
        formatter = None
        _qwenpaw_hub_routed = source == "hub"
        _qwenpaw_usage_identity = (
            {"hub_id": "hub", "user_id": "member"} if source == "hub" else None
        )

        async def __call__(self, **kwargs):
            assert usage_headers()["X-QwenPaw-Turn"]
            assert usage_headers()["X-QwenPaw-Call"]
            return SimpleNamespace(
                usage=SimpleNamespace(input_tokens=120, output_tokens=8)
            )

    wrapper = model_wrapper.TokenRecordingModelWrapper("fixture-provider", Model())

    async def process(request):
        # Exercise stream_one's own attribution setup, without calling any
        # BaseChannel lifecycle helper in the test.
        assert request.request_context["usage_scope"]["turn_id"]
        with model_session(request.request_context, request.session_id):
            await wrapper([])
        yield Event(
            object="message",
            status=RunStatus.Completed,
            type="message.completed",
            id="reply",
            created_at=1,
            message=Message(role="assistant", content=[TextContent(text="fixture")]),
        )
        if outcome == "failed":
            raise RuntimeError("fixture failure after model call")
        if outcome == "cancelled":
            raise asyncio.CancelledError

    channel = ConsoleChannel(process=process, enabled=True, bot_prefix="")
    channel.set_workspace(
        SimpleNamespace(agent_id="a", workspace_dir=tmp_path, session=None)
    )
    events = []
    try:
        async for frame in channel.stream_one(
            {
                "sender_id": "user",
                "content_parts": [TextContent(text="test")],
                "meta": {
                    "session_id": "session",
                    "request_context": {"usage_submission_id": "submission"},
                },
            }
        ):
            events.append(json.loads(frame.removeprefix("data: ")))
    except asyncio.CancelledError:
        assert outcome == "cancelled"
    summary = store.summary("a", "session", "user", "console")
    assert len(summary["turns"]) == 1
    assert summary["turns"][0]["status"] == outcome
    assert summary["running_turns"] == 0
    assert summary["calls"][0]["source"] == source
    assert summary["calls"][0]["usage"]["total_tokens"] == "128"
    if outcome != "cancelled":
        final = [e for e in events if e.get("usage", {}).get("accounting")][-1]
        assert final["usage"]["accounting"]["running_turns"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "is_last,reason,expected",
    [
        (True, "completed", "completed"),
        (True, "interrupted", "interrupted"),
        (False, "completed", "interrupted"),
    ],
)
async def test_consumer_can_close_after_sdk_terminal_chunk(
    tmp_path,
    monkeypatch,
    is_last,
    reason,
    expected,
):
    from qwenpaw.token_usage import conversation_store, model_wrapper

    store = ConversationUsageStore(tmp_path / "usage.db")
    monkeypatch.setattr(model_wrapper, "usage_store", lambda: store)
    monkeypatch.setattr(conversation_store, "usage_store", lambda: store)
    monkeypatch.setattr(
        model_wrapper,
        "get_token_usage_manager",
        lambda: SimpleNamespace(enqueue=lambda event: None),
    )

    class Model:
        credential = None
        model = "fixture"
        parameters = ChatModelBase.Parameters()
        stream = True
        context_size = 4096
        formatter = None

        async def __call__(self, **kwargs):
            async def stream():
                yield SimpleNamespace(
                    is_last=is_last,
                    finished_reason=reason,
                    usage=SimpleNamespace(input_tokens=120, output_tokens=8),
                )

            return stream()

    scope = store.begin_turn("a", "terminal-session", "u", "console")
    wrapper = model_wrapper.TokenRecordingModelWrapper("fixture", Model())
    with model_session({"usage_scope": scope}, "terminal-session"):
        stream = await wrapper([])
        await anext(stream)
        await stream.aclose()
    call = store.summary("a", "terminal-session", "u", "console")["calls"][0]
    assert call["status"] == expected
    assert call["usage"]["total_tokens"] == "128"
