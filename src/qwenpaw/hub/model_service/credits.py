# -*- coding: utf-8 -*-
"""Exact accounting units for Hub managed model requests."""

from __future__ import annotations

import re
import sqlite3

MICROS_PER_CREDIT = 1_000_000
DEFAULT_RATE = 100
MAX_ACCOUNTING_UNITS = 2**63 - 1


def _parse_scaled(value: str, places: int) -> int:
    if not re.fullmatch(rf"[0-9]{{1,19}}(?:\.[0-9]{{1,{places}}})?", value):
        raise ValueError("Use a nonnegative decimal string")
    whole, _, fraction = value.partition(".")
    return int(whole) * 10**places + int(fraction.ljust(places, "0"))


def parse_multiplier(value: str) -> int:
    rate = _parse_scaled(value, 2)
    if not 1 <= rate <= 100_000:
        raise ValueError("Credit multiplier must be between 0.01 and 1000")
    return rate


def parse_credits(value: str | None) -> int | None:
    if value is None:
        return None
    amount = _parse_scaled(value, 6)
    if amount > MAX_ACCOUNTING_UNITS:
        raise ValueError("Credit limit exceeds the accounting range")
    return amount


def format_scaled(value: int, scale: int) -> str:
    whole, fraction = divmod(value, scale)
    if not fraction:
        return str(whole)
    return f"{whole}.{str(fraction).zfill(len(str(scale)) - 1).rstrip('0')}"


def format_credits(value: int | None) -> str | None:
    return None if value is None else format_scaled(value, MICROS_PER_CREDIT)


def format_multiplier(value: int) -> str:
    return format_scaled(value, 100)


def bill(tokens: int, rate: int) -> int:
    """Round once per request without floating-point arithmetic."""
    return (tokens * rate + 99) // 100


def effective_rate(policy: dict, model: dict) -> int:
    if policy.get("credit_multipliers_enabled"):
        return model.get("credit_rate", DEFAULT_RATE)
    return DEFAULT_RATE


def credit_usage(usage: dict) -> dict:
    """Project integral amounts into the additive decimal API."""
    return {
        name: format_credits(usage[field])
        for name, field in (
            ("limit", "token_limit"),
            ("charged", "charged"),
            ("reserved", "reserved"),
            ("remaining", "remaining"),
            ("conservative", "conservative"),
        )
        if field in usage
    }


class _ExactSum:
    def __init__(self):
        self.total = None

    def step(self, value):
        if value is not None:
            self.total = (self.total or 0) + value

    def finalize(self):
        return None if self.total is None else str(self.total)


def aggregate(db, sql: str, params=()):
    """Keep SQLite aggregation fast, with an exact int64 overflow fallback."""
    try:
        return db.execute(sql, params).fetchall()
    except sqlite3.OperationalError as error:
        if "integer overflow" not in str(error):
            raise
    db.create_aggregate("hub_exact_sum", 1, _ExactSum)
    return db.execute(sql.replace("SUM(", "hub_exact_sum("), params).fetchall()
