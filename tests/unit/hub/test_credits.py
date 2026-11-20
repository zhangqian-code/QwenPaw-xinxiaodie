"""Credit migration and accounting boundaries for the Hub ledger."""

import pytest
from pydantic import ValidationError

from qwenpaw.hub.database import connect_hub_database, initialize_hub_database
from qwenpaw.hub.model_service.api_models import BudgetBody, ModelBody
from qwenpaw.hub.model_service.budget import TokenBudgetService
from qwenpaw.hub.model_service.credits import MAX_ACCOUNTING_UNITS
from qwenpaw.hub.model_service.storage import (
    SCHEMA,
    GovernanceStore,
    _CREDIT_DDL,
    _ATTRIBUTION_DDL,
)


def test_migration_preserves_legacy_usage_and_recovers_once(tmp_path):
    path = tmp_path / "control.db"
    initialize_hub_database(path)
    with connect_hub_database(path) as db:
        db.executescript(
            SCHEMA.replace(f",\n    {_ATTRIBUTION_DDL}", "")
            .replace(f",\n    {_CREDIT_DDL}", ""),
        )
        db.execute(
            "INSERT INTO hub_token_budgets VALUES ('organization', 2000000)",
        )
        for request_id, charge, actual, state in (
            ("old-settled", 800000, 800000, "settled"),
            ("old-inflight", 0, None, "dispatched"),
        ):
            db.execute(
                "INSERT INTO hub_model_requests VALUES "
                "(?, 'a', 'r', 'm', 'c', 1, '2026-11', 200000, ?, ?, ?, NULL, "
                "'2026-11-05T00:00:00+00:00', NULL)",
                (request_id, charge, actual, state),
            )

    store = GovernanceStore(path)
    budgets = TokenBudgetService(GovernanceStore(path))
    with store.connect() as db:
        before = budgets.usage(db, "organization", "2026-11")
        assert before["credits"]["remaining"] == "1"
        assert before["credits"]["reserved"] == "0.2"
    budgets.recover()
    budgets.recover()
    budgets.settle("old-inflight", 1)
    with store.connect() as db:
        after = budgets.usage(db, "organization", "2026-11")
        assert after["actual"] == 800000
        assert after["credits"] == {
            "limit": "2",
            "charged": "1",
            "reserved": "0",
            "remaining": "1",
            "conservative": "0.2",
        }
        rates = db.execute(
            "SELECT credit_rate FROM hub_model_requests"
        ).fetchall()
        assert [row[0] for row in rates] == [100, 100]


def test_exact_sum_cannot_wrap_budget_and_failed_audit_rolls_back(tmp_path):
    store = GovernanceStore(tmp_path / "control.db")
    budgets = TokenBudgetService(store)
    budgets.set_limit("organization", BudgetBody(monthly_credits="1"))
    with store.connect() as db:
        for request_id in ("first", "second"):
            db.execute(
                "INSERT INTO hub_model_requests "
                "(id, user_id, runtime_id, model_id, connection_id, revision, "
                "period, reserved, charged, status, created_at) VALUES "
                "(?, 'u', 'r', 'm', 'c', 1, '2026-11', 1, ?, 'settled', "
                "'2026-11-05T00:00:00+00:00')",
                (request_id, MAX_ACCOUNTING_UNITS),
            )
        assert budgets.usage(db, "organization", "2026-11")["credits"] == {
            "limit": "1",
            "charged": "18446744073709.551614",
            "reserved": "0",
            "remaining": "0",
            "conservative": "0",
        }

    def fail(*_):
        raise RuntimeError("audit unavailable")

    with pytest.raises(RuntimeError, match="audit unavailable"):
        budgets.set_limit(
            "organization",
            BudgetBody(monthly_credits="100"),
            audit_change=fail,
        )
    with store.connect() as db:
        assert budgets.limit(db, "organization") == 1_000_000


@pytest.mark.parametrize(
    "amount", ["-1", "1e1", "0.0000001", "9223372036854.775808"]
)
def test_invalid_budget_amounts_fail_validation(amount):
    with pytest.raises(ValidationError):
        BudgetBody(monthly_credits=amount)


def test_budget_units_and_multiplier_validation():
    assert BudgetBody(monthly_credits="0.000001").effective_limit == 1
    assert BudgetBody(monthly_credits="0").effective_limit == 0
    assert BudgetBody(monthly_credits=None).effective_limit is None
    with pytest.raises(ValidationError, match="Supply one budget unit"):
        BudgetBody(monthly_credits="0", token_limit=0)
    with pytest.raises(ValidationError):
        ModelBody(
            connection_id="c",
            upstream_model="m",
            name="model",
            credit_multiplier="1000.01",
        )
