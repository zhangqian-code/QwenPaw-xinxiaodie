import sqlite3

import pytest

from backend.store import ProjectStore, RevisionConflict, StoreError


@pytest.fixture()
def store(tmp_path):
    return ProjectStore(tmp_path / "project-hub.sqlite3")


def payload(name="项目 A", **overrides):
    value = {
        "name": name,
        "module": "公司项目",
        "status": "进行中",
        "owner": "小蝶",
        "started_on": "2026-11-01",
        "due_date": "2026-11-30",
        "progress": 20,
        "summary": "测试项目",
        "tags": ["测试"],
    }
    value.update(overrides)
    return value


def test_migration_creates_wal_database_and_empty_state(store):
    state = store.state()
    assert state["schema_version"] == 1
    assert state["revision"] == 0
    assert state["projects"] == []
    with store.connect() as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'",
            )
        }
    assert {"meta", "projects", "updates", "todos", "operations", "pending_plans"} <= tables


def test_crud_revision_conflict_cascade_and_persistence(store):
    created = store.create_project(payload(), expected_revision=0)
    project_id = created["project"]["id"]
    assert created["revision"] == 1

    with pytest.raises(RevisionConflict):
        store.update_project(project_id, {"progress": 50}, expected_revision=0)

    updated = store.update_project(project_id, {"progress": 50}, expected_revision=1)
    assert updated["project"]["progress"] == 50
    assert updated["revision"] == 2

    todo = store.add_todo(
        project_id,
        {"title": "完成验收", "due_date": "2026-11-20"},
        expected_revision=2,
    )
    store.add_update(
        project_id,
        {"kind": "progress", "text": "完成一半"},
        expected_revision=3,
    )
    state = store.state()
    assert state["projects"][0]["open_todo_count"] == 1
    assert state["projects"][0]["updates"][0]["text"] == "完成一半"

    reopened = ProjectStore(store.path)
    assert reopened.state()["projects"][0]["id"] == project_id
    assert reopened.state()["revision"] == 4

    reopened.delete_project(project_id, expected_revision=4)
    assert reopened.state()["projects"] == []
    with reopened.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM todos").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM updates").fetchone()[0] == 0
    assert todo["result"]


def test_undo_only_when_no_later_write(store):
    created = store.create_project(payload(), expected_revision=0)
    operation_id = created["operation_id"]
    undone = store.undo(operation_id, expected_revision=1)
    assert undone["revision"] == 2
    assert store.state()["projects"] == []

    second = store.create_project(payload("项目 B"), expected_revision=2)
    store.update_project(second["project"]["id"], {"progress": 80}, expected_revision=3)
    with pytest.raises(RevisionConflict):
        store.undo(second["operation_id"], expected_revision=4)


def test_seed_samples_is_repeat_safe_and_exportable(store):
    result = store.seed_samples(expected_revision=0)
    state = store.state()
    assert result["result"] == 12
    assert state["summary"]["project_count"] == 12
    assert state["seeded_at"]
    assert "overdue" in {
        signal
        for project in state["projects"]
        for signal in project["risk"]["signals"]
    }
    markdown = store.export_markdown()
    assert markdown.startswith("# 项目总控台")
    assert "订单结算服务重构" in markdown
    with pytest.raises(StoreError):
        store.seed_samples(expected_revision=1)


def test_reviewed_plan_applies_in_one_transaction(store):
    created = store.create_project(payload("旧项目"), expected_revision=0)
    project_id = created["project"]["id"]
    plan = {
        "intent": "mutate",
        "operations": [
            {
                "op": "update_project",
                "project_id": project_id,
                "fields": {"progress": 75, "due_date": "2026-12-01"},
                "preview": "更新旧项目进度为 75%",
            },
            {
                "op": "add_todo",
                "project_id": project_id,
                "fields": {"title": "准备发布说明", "due_date": "2026-11-28"},
                "preview": "新增待跟进：准备发布说明",
            },
        ],
    }
    plan_id = store.create_plan("更新项目", plan, "test", base_revision=1)
    applied = store.apply_plan(plan_id, expected_revision=1)
    assert applied["applied"] == 2
    assert applied["revision"] == 2
    project = store.get_project(project_id)
    assert project["progress"] == 75
    assert project["todos"][0]["title"] == "准备发布说明"
    with pytest.raises(Exception):
        store.pending_plan(plan_id)


def test_reviewed_plan_cannot_apply_after_an_intervening_write(store):
    created = store.create_project(payload("计划目标"), expected_revision=0)
    project_id = created["project"]["id"]
    plan_id = store.create_plan(
        "更新进度",
        {
            "intent": "mutate",
            "operations": [
                {
                    "op": "update_project",
                    "project_id": project_id,
                    "fields": {"progress": 90},
                },
            ],
        },
        "test",
        base_revision=1,
    )
    store.add_todo(project_id, {"title": "中途新增事项"}, expected_revision=1)
    with pytest.raises(RevisionConflict):
        store.apply_plan(plan_id, expected_revision=2)
    assert store.get_project(project_id)["progress"] == 20


def test_failed_mutation_rolls_back_without_revision_change(store):
    store.create_project(payload(), expected_revision=0)
    with pytest.raises(sqlite3.IntegrityError):
        with store.transaction() as connection:
            connection.execute(
                "INSERT INTO todos(id, project_id, title, created_at) VALUES ('bad', 'missing', 'x', 'now')",
            )
    assert store.state()["revision"] == 1
    assert store.state()["summary"]["open_todo_count"] == 0
