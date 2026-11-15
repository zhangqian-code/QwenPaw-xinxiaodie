from datetime import date

import pytest

from backend.domain import (
    ValidationError,
    answer_question,
    normalize_project_input,
    project_risk,
    summary,
)


def project(**overrides):
    value = {
        "id": "p1",
        "name": "结算重构",
        "module": "公司项目",
        "status": "进行中",
        "owner": "小蝶",
        "started_on": "2026-10-01",
        "due_date": "2026-11-10",
        "progress": 40,
        "tags": [],
        "updates": [],
        "todos": [],
    }
    value.update(overrides)
    return value


def test_overdue_and_blocked_are_both_preserved():
    risk = project_risk(
        project(status="阻塞"),
        today=date(2026, 11, 11),
    )
    assert risk.primary == "overdue"
    assert risk.signals == ("overdue", "blocked")
    assert risk.days_left == -1


def test_slipping_uses_time_progress_gap():
    risk = project_risk(
        project(
            started_on="2026-11-01",
            due_date="2026-11-21",
            progress=10,
        ),
        today=date(2026, 11, 11),
    )
    assert risk.primary == "slipping"


def test_project_input_is_strict_and_normalized():
    normalized = normalize_project_input(
        {
            "name": "  项目 A  ",
            "module": "研发",
            "status": "进行中",
            "progress": "56.4",
            "tags": "后端，AI,后端",
        },
    )
    assert normalized["name"] == "项目 A"
    assert normalized["progress"] == 56
    assert normalized["tags"] == ["后端", "AI"]
    with pytest.raises(ValidationError):
        normalize_project_input({"name": "", "progress": 101})


def test_summary_and_local_question_are_deterministic():
    items = [
        project(todos=[{"done": False}, {"done": True}]),
        project(
            id="p2",
            name="已完成项目",
            status="已完成",
            progress=100,
            due_date="2026-11-01",
        ),
    ]
    result = summary(items, today=date(2026, 11, 11))
    assert result["project_count"] == 2
    assert result["active_count"] == 1
    assert result["open_todo_count"] == 1
    answer = answer_question("结算重构现在怎么样？", items)
    assert "结算重构" in answer
    assert "进度 40%" in answer
