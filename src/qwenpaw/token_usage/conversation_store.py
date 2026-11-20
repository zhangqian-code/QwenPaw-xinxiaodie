"""Durable attribution for conversation turns and individual model calls."""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from functools import lru_cache
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ConversationUsageStore:
    """Keep usage independently of message rendering and stream connections."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS usage_identity (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    instance_id TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS usage_turns (
                    id TEXT PRIMARY KEY,
                    conversation_key TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    submission_id TEXT NOT NULL,
                    root_conversation_key TEXT NOT NULL,
                    root_turn_id TEXT NOT NULL,
                    parent_turn_id TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    owner_pid INTEGER NOT NULL DEFAULT 0,
                    backend TEXT NOT NULL DEFAULT 'qwenpaw',
                    UNIQUE(conversation_key, submission_id)
                );
                CREATE INDEX IF NOT EXISTS usage_turns_session
                    ON usage_turns(agent_id, session_id, user_id, channel);
                CREATE INDEX IF NOT EXISTS usage_turns_root
                    ON usage_turns(root_conversation_key, root_turn_id);
                CREATE TABLE IF NOT EXISTS usage_calls (
                    id TEXT PRIMARY KEY,
                    turn_id TEXT NOT NULL REFERENCES usage_turns(id),
                    source TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    model TEXT NOT NULL,
                    hub_binding TEXT,
                    status TEXT NOT NULL,
                    usage_json TEXT,
                    created_at TEXT NOT NULL,
                    completed_at TEXT
                );
                CREATE INDEX IF NOT EXISTS usage_calls_turn
                    ON usage_calls(turn_id);
            """)
            db.execute(
                "INSERT OR IGNORE INTO usage_identity VALUES(1, ?)",
                (uuid.uuid4().hex,),
            )
            self.instance_id = db.execute(
                "SELECT instance_id FROM usage_identity WHERE singleton=1",
            ).fetchone()[0]
            columns = {
                row["name"] for row in db.execute("PRAGMA table_info(usage_turns)")
            }
            if "owner_pid" not in columns:
                db.execute(
                    "ALTER TABLE usage_turns ADD COLUMN owner_pid INTEGER NOT NULL DEFAULT 0"
                )
            if "backend" not in columns:
                db.execute(
                    "ALTER TABLE usage_turns ADD COLUMN backend TEXT NOT NULL DEFAULT 'qwenpaw'"
                )
            for row in db.execute(
                "SELECT DISTINCT owner_pid FROM usage_turns WHERE status='running'",
            ).fetchall():
                pid = row["owner_pid"]
                try:
                    if not pid:
                        raise ProcessLookupError
                    os.kill(pid, 0)
                except ProcessLookupError:
                    db.execute(
                        "UPDATE usage_calls SET status='interrupted', completed_at=? "
                        "WHERE status='running' AND turn_id IN "
                        "(SELECT id FROM usage_turns WHERE owner_pid=?)",
                        (now(), pid),
                    )
                    db.execute(
                        "UPDATE usage_turns SET status='interrupted', completed_at=? "
                        "WHERE status='running' AND owner_pid=?",
                        (now(), pid),
                    )
                except PermissionError:
                    # A process owned by another local account may still run.
                    continue

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def conversation_key(self, agent_id, session_id, user_id, channel):
        identity = [
            self.instance_id,
            agent_id,
            session_id,
            user_id,
            channel,
        ]
        return sha256(json.dumps(identity).encode()).hexdigest()

    def begin_turn(
        self,
        agent_id,
        session_id,
        user_id,
        channel,
        submission_id=None,
        parent=None,
    ):
        key = self.conversation_key(agent_id, session_id, user_id, channel)
        turn_id = uuid.uuid4().hex
        submission_id = submission_id or turn_id
        parent = parent or {}
        # A caller cannot move another local user's work into its own history.
        if parent.get("user_id") != user_id:
            parent = {}
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            parent_row = db.execute(
                "SELECT * FROM usage_turns WHERE id=? AND user_id=?",
                (parent.get("turn_id"), user_id),
            ).fetchone()
            parent = (
                {
                    "turn_id": parent_row["id"],
                    "root_turn_id": parent_row["root_turn_id"],
                    "root_conversation_key": parent_row["root_conversation_key"],
                }
                if parent_row
                else {}
            )
            db.execute(
                "INSERT OR IGNORE INTO usage_turns "
                "(id,conversation_key,agent_id,session_id,user_id,channel,"
                "submission_id,root_conversation_key,root_turn_id,parent_turn_id,"
                "status,created_at,owner_pid) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    turn_id,
                    key,
                    agent_id,
                    session_id,
                    user_id,
                    channel,
                    submission_id,
                    parent.get("root_conversation_key", key),
                    parent.get("root_turn_id", turn_id),
                    parent.get("turn_id"),
                    "running",
                    now(),
                    os.getpid(),
                ),
            )
            row = db.execute(
                "SELECT * FROM usage_turns WHERE conversation_key=? "
                "AND submission_id=?",
                (key, submission_id),
            ).fetchone()
        return {
            "conversation_key": key,
            "turn_id": row["id"],
            "root_conversation_key": row["root_conversation_key"],
            "root_turn_id": row["root_turn_id"],
            "parent_turn_id": row["parent_turn_id"],
            "user_id": user_id,
            "client_instance_id": self.instance_id,
        }

    def finish_turn(self, turn_id, status):
        with self.connect() as db:
            db.execute(
                "UPDATE usage_turns SET status=?, completed_at=? "
                "WHERE id=? AND status='running'",
                (status, now(), turn_id),
            )

    def set_backend(self, turn_id, backend):
        with self.connect() as db:
            db.execute(
                "UPDATE usage_turns SET backend=? WHERE id=?", (backend, turn_id)
            )

    def begin_call(self, scope, provider_id, model, hub_binding=None, source=None):
        call_id = uuid.uuid4().hex
        source = source or (
            "hub" if provider_id == "hub-managed" else "self_configured"
        )
        with self.connect() as db:
            db.execute(
                "INSERT INTO usage_calls VALUES(?,?,?,?,?,?,?,NULL,?,NULL)",
                (
                    call_id,
                    scope["turn_id"],
                    source,
                    provider_id,
                    model,
                    json.dumps(hub_binding) if hub_binding else None,
                    "running",
                    now(),
                ),
            )
        return {**scope, "call_id": call_id}

    def finish_call(self, call_id, usage, status):
        with self.connect() as db:
            db.execute(
                "UPDATE usage_calls SET status=?, usage_json=?, completed_at=? "
                "WHERE id=? AND completed_at IS NULL",
                (status, json.dumps(usage) if usage else None, now(), call_id),
            )

    def summary(self, agent_id, session_id, user_id, channel, turn_id=None):
        key = self.conversation_key(agent_id, session_id, user_id, channel)
        with self.connect() as db:
            clauses = ["(t.root_conversation_key=? OR t.conversation_key=?)"]
            args = [key, key]
            if turn_id:
                clauses.append("(t.root_turn_id=? OR t.id=?)")
                args.extend([turn_id, turn_id])
            turns = [
                dict(row)
                for row in db.execute(
                    "SELECT t.* FROM usage_turns t WHERE "
                    + " AND ".join(clauses)
                    + " ORDER BY created_at",
                    args,
                )
            ]
            calls = [
                dict(row)
                for row in db.execute(
                    "SELECT c.*, t.root_turn_id FROM usage_calls c "
                    "JOIN usage_turns t ON t.id=c.turn_id WHERE "
                    + " AND ".join(clauses)
                    + " ORDER BY c.created_at",
                    args,
                )
            ]
        groups = {}
        bindings = {}
        missing = 0
        for call in calls:
            usage = json.loads(call.pop("usage_json") or "null")
            binding = json.loads(call.pop("hub_binding") or "null")
            if binding:
                bindings[binding["hub_id"] + ":" + binding["user_id"]] = binding
            group_key = (call["source"], call["provider_id"], call["model"])
            group = groups.setdefault(
                group_key,
                {
                    "source": call["source"],
                    "provider_id": call["provider_id"],
                    "model": call["model"],
                    "calls": 0,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                    "missing_usage": 0,
                },
            )
            group["calls"] += 1
            if usage:
                for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
                    group[field] += int(usage.get(field, 0) or 0)
            else:
                missing += 1
                group["missing_usage"] += 1
            if usage:
                usage = {
                    **usage,
                    **{
                        field: str(usage[field])
                        for field in (
                            "prompt_tokens",
                            "completion_tokens",
                            "total_tokens",
                            "cache_read_tokens",
                            "cache_write_tokens",
                            "cache_eligible_input_tokens",
                        )
                        if field in usage
                    },
                }
            call["usage"] = usage
            call["hub_binding"] = binding
        for group in groups.values():
            for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
                group[field] = str(group[field])
        incomplete = missing or any(t["backend"] != "qwenpaw" for t in turns)
        return {
            "schema_version": 2,
            "conversation_key": key,
            "turn_id": turn_id,
            "turns": turns,
            "calls": calls,
            "groups": list(groups.values()),
            "hub_bindings": list(bindings.values()),
            "hub_calls": sum(c["source"] == "hub" for c in calls),
            "hub_expected_calls": sum(
                c["source"] == "hub" and c["status"] != "not_admitted" for c in calls
            ),
            "running_calls": sum(c["status"] == "running" for c in calls),
            "running_turns": sum(t["status"] == "running" for t in turns),
            "coverage": ("partial" if calls else "unavailable")
            if incomplete
            else "complete",
            "is_child": any(t["root_conversation_key"] != key for t in turns),
        }


def usage_store() -> ConversationUsageStore:
    from ..constant import WORKING_DIR

    return _store(WORKING_DIR / "usage" / "conversations.db")


@lru_cache(maxsize=16)
def _store(path):
    return ConversationUsageStore(path)
