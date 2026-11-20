# -*- coding: utf-8 -*-
"""Conversation-scoped routing without mutable shared client headers."""

from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
from typing import Iterator

_SESSION: ContextVar[str | None] = ContextVar(f"model_session", default=None)
_USAGE: ContextVar[dict | None] = ContextVar("model_usage_scope", default=None)
_CALL: ContextVar[dict | None] = ContextVar("model_usage_call", default=None)


@contextmanager
def model_session(context: dict, fallback: str) -> Iterator[None]:
    """Isolate stable session identity across concurrent conversations."""
    session = context.get(f"session_id") or fallback
    scope = context.get(f"agent_id", f"")
    tenant = context.get(f"runtime_id", f"")
    value = sha256(f"{tenant}:{scope}:{session}".encode()).hexdigest()
    token = _SESSION.set(value)
    usage_token = _USAGE.set(context.get("usage_scope", _USAGE.get()))
    try:
        yield
    finally:
        _USAGE.reset(usage_token)
        _SESSION.reset(token)


def current_usage_scope() -> dict | None:
    return _CALL.get() or _USAGE.get()


@contextmanager
def usage_call(scope: dict | None):
    token = _CALL.set(scope)
    try:
        yield
    finally:
        _CALL.reset(token)


def usage_headers() -> dict[str, str]:
    scope = current_usage_scope() or {}
    if not isinstance(scope, dict):
        return {}
    return {
        "X-QwenPaw-" + name.replace("_", "-"): str(scope[key])
        for name, key in (
            ("Conversation", "conversation_key"),
            ("Turn", "turn_id"),
            ("Root-Conversation", "root_conversation_key"),
            ("Root-Turn", "root_turn_id"),
            ("Call", "call_id"),
        )
        if scope.get(key)
    }


def session_header(fallback: str) -> str:
    """Use a stable model-instance ID for calls outside an agent turn."""
    return _SESSION.get() or fallback


def with_session_header(
    headers: dict,
    name: str | None,
    fallback: str,
) -> dict:
    """Add the provider's session header to SDK client default headers.

    ``prepare_request`` attaches it to inference calls, but connection
    tests and probes go through ``_client()`` and were left without it:
    OpenCode Go answers those with ``400 MissingSessionID``.  A user value
    wins only when it is non-blank; the endpoint rejects an empty header
    like a missing one.
    """
    if not name:
        return headers
    for key in [key for key in headers if key.lower() == name.lower()]:
        if not str(headers[key]).strip():
            del headers[key]
    if not any(key.lower() == name.lower() for key in headers):
        headers[name] = session_header(fallback)
    return headers
