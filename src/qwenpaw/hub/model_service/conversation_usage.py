"""Owner-scoped attribution and exact conversation accounting."""

import re

from fastapi import HTTPException

from .credits import format_credits, format_multiplier

ATTRIBUTION_FIELDS = (
    "conversation_key",
    "turn_id",
    "root_conversation_key",
    "root_turn_id",
    "call_id",
)
HEADERS = (
    "X-QwenPaw-Conversation",
    "X-QwenPaw-Turn",
    "X-QwenPaw-Root-Conversation",
    "X-QwenPaw-Root-Turn",
    "X-QwenPaw-Call",
)


def read_attribution(headers):
    values = {
        field: headers.get(header) for field, header in zip(ATTRIBUTION_FIELDS, HEADERS)
    }
    if not any(values.values()):
        return {}
    for value in values.values():
        if value is not None and not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
            raise HTTPException(422, "hub_invalid_usage_reference")
    if not values["conversation_key"] or not values["turn_id"]:
        raise HTTPException(422, "hub_incomplete_usage_reference")
    values["root_conversation_key"] = (
        values["root_conversation_key"] or values["conversation_key"]
    )
    values["root_turn_id"] = values["root_turn_id"] or values["turn_id"]
    return values


def conversation_usage(
    store,
    user_id,
    conversation_key,
    turn_id=None,
    include_children=True,
):
    conversation_field = (
        "root_conversation_key" if include_children else "conversation_key"
    )
    turn_field = "root_turn_id" if include_children else "turn_id"
    clauses = ["user_id=?", f"{conversation_field}=?"]
    args = [user_id, conversation_key]
    if turn_id:
        clauses.append(f"{turn_field}=?")
        args.append(turn_id)
    with store.connect() as db:
        db.execute("BEGIN")
        rows = db.execute(
            "SELECT * FROM hub_model_requests WHERE "
            + " AND ".join(clauses)
            + " ORDER BY created_at, id",
            args,
        ).fetchall()
        identity = store.usage_identity(user_id, db)
    charged = reserved = conservative = pending = 0
    periods = set()
    turns = {}
    details = []
    for row in rows:
        amount = row["charged_credit_micros"]
        amount = row["charged"] if amount is None else amount
        held = row["reserved_credit_micros"]
        held = row["reserved"] if held is None else held
        running = row["status"] in {"reserved", "dispatched"}
        charged += amount
        reserved += held if running else 0
        conservative += amount if row["status"] == "conservative" else 0
        pending += int(running)
        periods.add(row["period"])
        group = turns.setdefault(
            row["root_turn_id"],
            {
                "turn_id": row["root_turn_id"],
                "charged_micros": 0,
                "reserved_micros": 0,
                "requests": 0,
                "pending_requests": 0,
            },
        )
        group["charged_micros"] += amount
        group["reserved_micros"] += held if running else 0
        group["requests"] += 1
        group["pending_requests"] += int(running)
        details.append(
            {
                "request_id": row["id"],
                "call_id": row["call_id"],
                "turn_id": row["turn_id"],
                "root_turn_id": row["root_turn_id"],
                "model_id": row["model_id"],
                "status": row["status"],
                "model_name": row["model_name"] or row["model_id"],
                "actual_tokens": None if row["actual"] is None else str(row["actual"]),
                "credit_multiplier": format_multiplier(row["credit_rate"]),
                "charged_credits": format_credits(amount),
                "reserved_credits": format_credits(held if running else 0),
                "created_at": row["created_at"],
            }
        )
    for group in turns.values():
        group["charged_credits"] = format_credits(group.pop("charged_micros"))
        group["reserved_credits"] = format_credits(group.pop("reserved_micros"))
    return {
        **identity,
        "conversation_key": conversation_key,
        "turn_id": turn_id,
        "credits": {
            "charged": format_credits(charged),
            "reserved": format_credits(reserved),
            "conservative": format_credits(conservative),
        },
        "requests": len(rows),
        "pending_requests": pending,
        "accounting_state": "pending" if pending else "settled",
        "periods": sorted(periods),
        "turns": list(turns.values()),
        "details": details,
    }
