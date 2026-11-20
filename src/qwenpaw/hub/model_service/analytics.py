# -*- coding: utf-8 -*-
"""Date-scoped model and member analytics from the gateway ledger."""

import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .credits import credit_usage, format_credits, format_multiplier


def _date_bounds(zone, start_date, end_date):
    if not 0 <= (end_date - start_date).days < 365:
        raise ValueError("Usage range must contain 1 to 365 days")
    start = datetime.combine(start_date, time.min, zone)
    end = datetime.combine(end_date + timedelta(days=1), time.min, zone)
    return tuple(
        instant.astimezone(timezone.utc).isoformat()
        for instant in (start, end)
    )


def usage_details(store, start_date: date, end_date: date):
    """Aggregate metadata only, preserving the ledger's charging semantics."""
    with store.connect() as db:
        db.execute("BEGIN")
        zone = ZoneInfo(store.settings(db)["timezone"])
        records = db.execute(
            "SELECT r.created_at, r.user_id, r.model_id, "
            "COALESCE(r.charged_credit_micros, r.charged) AS charged, "
            "COALESCE(r.reserved_credit_micros, r.reserved) AS reserved, "
            "r.actual, r.status, r.error, u.username, "
            "json_extract(m.value_json, '$.name') AS model_name "
            "FROM hub_model_requests r "
            "LEFT JOIN hub_users u ON u.user_id = r.user_id "
            "LEFT JOIN hub_managed_models m ON m.id = r.model_id "
            "WHERE r.created_at >= ? AND r.created_at < ? "
            "ORDER BY r.created_at",
            _date_bounds(zone, start_date, end_date),
        )
        groups = {}
        for row in records:
            day = datetime.fromisoformat(row["created_at"])
            label = day.astimezone(zone).date().isoformat()
            key = (label, row["user_id"], row["model_id"])
            group = groups.setdefault(
                key,
                {
                    "date": label,
                    "user_id": row["user_id"],
                    "username": row["username"] or row["user_id"],
                    "model_id": row["model_id"],
                    "model_name": row["model_name"] or row["model_id"],
                    "requests": 0,
                    "charged": 0,
                    "actual": 0,
                    "reserved": 0,
                    "conservative": 0,
                    "failures": 0,
                },
            )
            group["requests"] += 1
            group["charged"] += row["charged"]
            group["actual"] += row["actual"] or 0
            group["failures"] += int(row["error"] is not None)
            if row["status"] in {"reserved", "dispatched"}:
                group["reserved"] += row["reserved"]
            if row["status"] == "conservative":
                group["conservative"] += row["charged"]
        rows = [
            {**group, "credits": credit_usage(group)}
            for group in groups.values()
        ]
        return {"timezone": str(zone), "rows": rows, "credit_accounting": True}


def usage_requests(
    store,
    start_date,
    end_date,
    *,
    limit,
    cursor=None,
    user_id=None,
    model_id=None,
    status=None,
    conversation_key=None,
    turn_id=None,
):
    """Read one keyset page of immutable accounting details."""
    with store.connect() as db:
        db.execute("BEGIN")
        zone = ZoneInfo(store.settings(db)["timezone"])
        params = list(_date_bounds(zone, start_date, end_date))
        clauses = ["created_at >= ?", "created_at < ?"]
        for name, value in (
            ("user_id", user_id),
            ("model_id", model_id),
            ("status", status),
            ("root_conversation_key", conversation_key),
            ("root_turn_id", turn_id),
        ):
            if value is not None:
                clauses.append(f"{name} = ?")
                params.append(value)
        if cursor is not None:
            created_at, _, request_id = cursor.partition("/")
            try:
                if not re.fullmatch(r"[0-9a-f]{32}", request_id):
                    raise ValueError
                instant = datetime.fromisoformat(created_at)
                if instant.tzinfo is None:
                    raise ValueError
            except ValueError as exc:
                raise ValueError("Invalid usage cursor") from exc
            clauses.append("(created_at, id) < (?, ?)")
            params.extend((created_at, request_id))
        predicate = " AND ".join(clauses)
        rows = db.execute(
            "SELECT id, user_id, model_id, runtime_id, status, created_at, "
            "period, actual, credit_rate, conversation_key, turn_id, "
            "root_conversation_key, root_turn_id, "
            "COALESCE(reserved_credit_micros, reserved) AS reserved_credit, "
            "COALESCE(charged_credit_micros, charged) AS charged_credit "
            f"FROM hub_model_requests WHERE {predicate} "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            (*params, limit + 1),
        ).fetchall()
    page = rows[:limit]
    return {
        "rows": [
            {
                "request_id": row["id"],
                "conversation_key": row["conversation_key"],
                "turn_id": row["turn_id"],
                "root_conversation_key": row["root_conversation_key"],
                "root_turn_id": row["root_turn_id"],
                "user_id": row["user_id"],
                "model_id": row["model_id"],
                "status": row["status"],
                "created_at": row["created_at"],
                "period": row["period"],
                "actual_tokens": (
                    None if row["actual"] is None else str(row["actual"])
                ),
                "credit_multiplier": format_multiplier(row["credit_rate"]),
                "reserved_credits": format_credits(row["reserved_credit"]),
                "charged_credits": format_credits(row["charged_credit"]),
                "admin_test": row["runtime_id"] == "admin-test",
            }
            for row in page
        ],
        "next_cursor": (
            f"{page[-1]['created_at']}/{page[-1]['id']}"
            if len(rows) > limit
            else None
        ),
    }
