import importlib
import sys
from types import ModuleType

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.store import ProjectStore


class _StandalonePawApp:
    """Only the registration surface needed to import plugin.py in isolation."""

    def __init__(self, name="", *, app_id=""):
        self.name = name
        self.app_id = app_id

    def include_router(self, _router):
        return None

    def tool(self, *_args, **_kwargs):
        return lambda function: function


def _load_plugin_module():
    parent = ModuleType("qwenpaw")
    parent.__path__ = []
    pawapp = ModuleType("qwenpaw.pawapp")
    pawapp.PawApp = _StandalonePawApp
    pawapp.get_ctx = lambda: None
    previous_parent = sys.modules.get("qwenpaw")
    previous_pawapp = sys.modules.get("qwenpaw.pawapp")
    sys.modules["qwenpaw"] = parent
    sys.modules["qwenpaw.pawapp"] = pawapp
    try:
        return importlib.import_module("plugin")
    finally:
        if previous_parent is None:
            sys.modules.pop("qwenpaw", None)
        else:
            sys.modules["qwenpaw"] = previous_parent
        if previous_pawapp is None:
            sys.modules.pop("qwenpaw.pawapp", None)
        else:
            sys.modules["qwenpaw.pawapp"] = previous_pawapp


project_plugin = _load_plugin_module()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path / "api.sqlite3")
    monkeypatch.setattr(project_plugin, "STORE", store)
    application = FastAPI()
    application.include_router(project_plugin.router, prefix="/api/project-hub")
    application.dependency_overrides[project_plugin.get_ctx] = lambda: None
    with TestClient(application) as test_client:
        yield test_client


def test_status_state_crud_and_conflict(client):
    status = client.get("/api/project-hub/status")
    assert status.status_code == 200
    assert status.json()["database"] == "sqlite"

    created = client.post(
        "/api/project-hub/projects",
        json={
            "revision": 0,
            "name": "发布平台",
            "module": "公司项目",
            "status": "进行中",
            "progress": 30,
            "due_date": "2026-12-01",
        },
    )
    assert created.status_code == 200
    project_id = created.json()["project"]["id"]

    conflict = client.patch(
        f"/api/project-hub/projects/{project_id}",
        json={"revision": 0, "progress": 60},
    )
    assert conflict.status_code == 409

    updated = client.patch(
        f"/api/project-hub/projects/{project_id}",
        json={"revision": 1, "progress": 60},
    )
    assert updated.status_code == 200
    assert updated.json()["project"]["progress"] == 60

    todo = client.post(
        f"/api/project-hub/projects/{project_id}/todos",
        json={"revision": 2, "title": "灰度验证", "due_date": "2026-11-29"},
    )
    assert todo.status_code == 200
    state = client.get("/api/project-hub/state").json()
    assert state["revision"] == 3
    assert state["projects"][0]["todos"][0]["title"] == "灰度验证"


def test_seed_query_report_export_and_undo(client):
    seeded = client.post("/api/project-hub/seed", json={"revision": 0})
    assert seeded.status_code == 200
    operation_id = seeded.json()["operation_id"]

    answer = client.post("/api/project-hub/query", json={"question": "哪些项目逾期？"})
    assert answer.status_code == 200
    assert "已逾期项目" in answer.json()["answer"]

    report = client.get("/api/project-hub/reports/risks")
    assert report.status_code == 200
    assert "# 项目风险清单" in report.text

    exported = client.get("/api/project-hub/export")
    assert exported.status_code == 200
    assert "订单结算服务重构" in exported.text
    assert "attachment" in exported.headers["content-disposition"]

    undone = client.post(
        "/api/project-hub/undo",
        json={"operation_id": operation_id, "revision": 1},
    )
    assert undone.status_code == 200
    assert client.get("/api/project-hub/state").json()["projects"] == []


def test_ai_rule_plan_is_previewed_then_confirmed(client):
    created = client.post(
        "/api/project-hub/projects",
        json={"revision": 0, "name": "订单重构", "module": "公司项目", "progress": 20},
    ).json()
    project_id = created["project"]["id"]

    planned = client.post(
        "/api/project-hub/ai/plan",
        json={"instruction": "把订单重构进度调到 80%", "revision": 1},
    )
    assert planned.status_code == 200
    body = planned.json()
    assert body["source"] == "rules"
    assert body["plan"]["operations"][0]["preview"] == "更新「订单重构」：进度→80"

    # Planning is read-only.
    assert client.get("/api/project-hub/state").json()["projects"][0]["progress"] == 20

    applied = client.post(
        "/api/project-hub/ai/apply",
        json={"plan_id": body["plan_id"], "revision": 1},
    )
    assert applied.status_code == 200
    state = client.get("/api/project-hub/state").json()
    assert state["projects"][0]["id"] == project_id
    assert state["projects"][0]["progress"] == 80


def test_validation_error_is_safe(client):
    response = client.post(
        "/api/project-hub/projects",
        json={"revision": 0, "name": "", "progress": 101},
    )
    assert response.status_code == 400
    assert "不能为空" in response.json()["detail"]
