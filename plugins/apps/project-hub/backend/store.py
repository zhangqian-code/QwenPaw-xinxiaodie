"""SQLite persistence for Project Hub.

The database lives in QwenPaw's persistent plugin-data directory by default,
not inside the installed plugin package. Updates and uninstall/reinstall do not
silently replace user data.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

from .domain import (
    UPDATE_KINDS,
    ValidationError,
    enrich_project,
    normalize_project_input,
    parse_date,
    short_text,
    sort_projects,
    summary,
    utc_now,
)

SCHEMA_VERSION = 1


class StoreError(RuntimeError):
    """Base persistence error exposed as a safe API message."""


class RevisionConflict(StoreError):
    """Raised when a client writes against an obsolete state revision."""


class NotFound(StoreError):
    """Raised when a requested domain object does not exist."""


def default_database_path() -> Path:
    override = os.getenv("PROJECT_HUB_DATABASE_PATH", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    data_dir = os.getenv("PROJECT_HUB_DATA_DIR", "").strip()
    if data_dir:
        return Path(data_dir).expanduser().resolve() / "project-hub.sqlite3"
    try:
        from qwenpaw.constant import WORKING_DIR

        return Path(WORKING_DIR) / "plugin-data" / "project-hub" / "project-hub.sqlite3"
    except Exception:  # pragma: no cover - standalone development fallback
        return Path.home() / ".qwenpaw" / "plugin-data" / "project-hub" / "project-hub.sqlite3"


class ProjectStore:
    """Transactional repository with migrations, CAS revision, and undo log."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or default_database_path()).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.migrate()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            connection = self.connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                yield connection
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    def migrate(self) -> None:
        with self.transaction() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    module TEXT NOT NULL,
                    status TEXT NOT NULL,
                    owner TEXT NOT NULL DEFAULT '',
                    started_on TEXT NOT NULL DEFAULT '',
                    due_date TEXT NOT NULL DEFAULT '',
                    progress INTEGER NOT NULL DEFAULT 0 CHECK(progress BETWEEN 0 AND 100),
                    link TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_projects_module ON projects(module);
                CREATE INDEX IF NOT EXISTS idx_projects_status ON projects(status);
                CREATE INDEX IF NOT EXISTS idx_projects_due_date ON projects(due_date);
                CREATE TABLE IF NOT EXISTS updates (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_updates_project ON updates(project_id, created_at DESC);
                CREATE TABLE IF NOT EXISTS todos (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    owner TEXT NOT NULL DEFAULT '',
                    due_date TEXT NOT NULL DEFAULT '',
                    done INTEGER NOT NULL DEFAULT 0,
                    done_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_todos_project ON todos(project_id, done, due_date);
                CREATE TABLE IF NOT EXISTS operations (
                    id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    before_json TEXT NOT NULL,
                    after_json TEXT NOT NULL,
                    base_revision INTEGER NOT NULL,
                    committed_revision INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    undone_at TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS pending_plans (
                    id TEXT PRIMARY KEY,
                    base_revision INTEGER NOT NULL,
                    instruction TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    source TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """,
            )
            defaults = {
                "schema_version": str(SCHEMA_VERSION),
                "revision": "0",
                "seeded_at": "",
            }
            for key, value in defaults.items():
                connection.execute(
                    "INSERT OR IGNORE INTO meta(key, value) VALUES (?, ?)",
                    (key, value),
                )
            version = int(self._meta(connection, "schema_version", "0"))
            if version > SCHEMA_VERSION:
                raise StoreError(f"数据库版本 {version} 高于当前插件支持的 {SCHEMA_VERSION}")

    @staticmethod
    def _meta(connection: sqlite3.Connection, key: str, default: str = "") -> str:
        row = connection.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return str(row[0]) if row else default

    @staticmethod
    def _set_meta(connection: sqlite3.Connection, key: str, value: Any) -> None:
        connection.execute(
            "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )

    def revision(self, connection: sqlite3.Connection | None = None) -> int:
        if connection is not None:
            return int(self._meta(connection, "revision", "0"))
        with self.connect() as current:
            return int(self._meta(current, "revision", "0"))

    def _require_revision(self, connection: sqlite3.Connection, expected: int | None) -> int:
        current = self.revision(connection)
        if expected is not None and expected != current:
            raise RevisionConflict(f"数据已更新：当前修订为 {current}，请重新加载后重试")
        return current

    def _bump(self, connection: sqlite3.Connection) -> int:
        value = self.revision(connection) + 1
        self._set_meta(connection, "revision", value)
        return value

    @staticmethod
    def _project_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        try:
            item["tags"] = json.loads(item.pop("tags_json"))
        except (json.JSONDecodeError, TypeError):
            item["tags"] = []
        return item

    def _read_projects(self, connection: sqlite3.Connection) -> list[dict[str, Any]]:
        projects = [self._project_row(row) for row in connection.execute("SELECT * FROM projects")]
        by_id = {item["id"]: item for item in projects}
        for item in projects:
            item["updates"] = []
            item["todos"] = []
        for row in connection.execute("SELECT * FROM updates ORDER BY created_at DESC"):
            item = dict(row)
            project = by_id.get(item.pop("project_id"))
            if project is not None:
                project["updates"].append(item)
        for row in connection.execute("SELECT * FROM todos ORDER BY done, due_date, created_at"):
            item = dict(row)
            item["done"] = bool(item["done"])
            project = by_id.get(item.pop("project_id"))
            if project is not None:
                project["todos"].append(item)
        return projects

    def state(self) -> dict[str, Any]:
        with self.connect() as connection:
            projects = sort_projects(self._read_projects(connection))
            modules = sorted({str(item.get("module") or "其他项目") for item in projects})
            return {
                "schema_version": int(self._meta(connection, "schema_version", str(SCHEMA_VERSION))),
                "revision": self.revision(connection),
                "seeded_at": self._meta(connection, "seeded_at", ""),
                "modules": modules,
                "projects": projects,
                "summary": summary(projects),
            }

    def _snapshot(self, connection: sqlite3.Connection) -> dict[str, Any]:
        return {"projects": self._read_projects(connection), "seeded_at": self._meta(connection, "seeded_at", "")}

    def _restore_snapshot(self, connection: sqlite3.Connection, snapshot: dict[str, Any]) -> None:
        connection.execute("DELETE FROM projects")
        for project in snapshot.get("projects", []):
            raw = normalize_project_input(project)
            connection.execute(
                """INSERT INTO projects(
                    id, name, module, status, owner, started_on, due_date, progress,
                    link, summary, tags_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    project["id"], raw["name"], raw["module"], raw["status"], raw["owner"],
                    raw["started_on"], raw["due_date"], raw["progress"], raw["link"],
                    raw["summary"], json.dumps(raw["tags"], ensure_ascii=False),
                    project.get("created_at") or utc_now(), project.get("updated_at") or utc_now(),
                ),
            )
            for update in project.get("updates", []):
                connection.execute(
                    "INSERT INTO updates(id, project_id, kind, text, created_at) VALUES (?, ?, ?, ?, ?)",
                    (update["id"], project["id"], update["kind"], update["text"], update["created_at"]),
                )
            for todo in project.get("todos", []):
                connection.execute(
                    """INSERT INTO todos(id, project_id, title, owner, due_date, done, done_at, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        todo["id"], project["id"], todo["title"], todo.get("owner", ""),
                        todo.get("due_date", ""), int(bool(todo.get("done"))), todo.get("done_at", ""),
                        todo.get("created_at") or utc_now(),
                    ),
                )
        self._set_meta(connection, "seeded_at", snapshot.get("seeded_at", ""))

    def _record_operation(
        self,
        connection: sqlite3.Connection,
        kind: str,
        before: dict[str, Any],
        after: dict[str, Any],
        base_revision: int,
        committed_revision: int,
    ) -> str:
        operation_id = str(uuid4())
        connection.execute(
            """INSERT INTO operations(
                id, kind, before_json, after_json, base_revision, committed_revision, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                operation_id,
                kind,
                json.dumps(before, ensure_ascii=False),
                json.dumps(after, ensure_ascii=False),
                base_revision,
                committed_revision,
                utc_now(),
            ),
        )
        return operation_id

    def _mutate(self, kind: str, expected_revision: int | None, callback) -> dict[str, Any]:
        with self.transaction() as connection:
            base = self._require_revision(connection, expected_revision)
            before = self._snapshot(connection)
            result = callback(connection)
            committed = self._bump(connection)
            after = self._snapshot(connection)
            operation_id = self._record_operation(connection, kind, before, after, base, committed)
            return {"revision": committed, "operation_id": operation_id, "result": result}

    def create_project(self, payload: dict[str, Any], expected_revision: int | None = None) -> dict[str, Any]:
        values = normalize_project_input(payload)

        def create(connection: sqlite3.Connection):
            project_id = str(uuid4())
            now = utc_now()
            connection.execute(
                """INSERT INTO projects(
                    id, name, module, status, owner, started_on, due_date, progress,
                    link, summary, tags_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    project_id, values["name"], values["module"], values["status"], values["owner"],
                    values["started_on"], values["due_date"], values["progress"], values["link"],
                    values["summary"], json.dumps(values["tags"], ensure_ascii=False), now, now,
                ),
            )
            return project_id

        changed = self._mutate("create_project", expected_revision, create)
        return {**changed, "project": self.get_project(changed["result"])}

    def get_project(self, project_id: str) -> dict[str, Any]:
        state = self.state()
        for project in state["projects"]:
            if project["id"] == project_id:
                return project
        raise NotFound("项目不存在")

    def update_project(self, project_id: str, payload: dict[str, Any], expected_revision: int | None = None) -> dict[str, Any]:
        values = normalize_project_input(payload, partial=True)
        if not values:
            raise ValidationError("没有可更新的字段")

        def update(connection: sqlite3.Connection):
            if not connection.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
                raise NotFound("项目不存在")
            mapping = {"tags": "tags_json"}
            clauses, params = [], []
            for key, value in values.items():
                clauses.append(f"{mapping.get(key, key)} = ?")
                params.append(json.dumps(value, ensure_ascii=False) if key == "tags" else value)
            clauses.append("updated_at = ?")
            params.extend([utc_now(), project_id])
            connection.execute(f"UPDATE projects SET {', '.join(clauses)} WHERE id = ?", params)
            return project_id

        changed = self._mutate("update_project", expected_revision, update)
        return {**changed, "project": self.get_project(project_id)}

    def delete_project(self, project_id: str, expected_revision: int | None = None) -> dict[str, Any]:
        def delete(connection: sqlite3.Connection):
            result = connection.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            if not result.rowcount:
                raise NotFound("项目不存在")
            return project_id

        return self._mutate("delete_project", expected_revision, delete)

    def add_update(self, project_id: str, payload: dict[str, Any], expected_revision: int | None = None) -> dict[str, Any]:
        text = short_text(payload.get("text"), field="进展内容", maximum=4000, required=True)
        kind = str(payload.get("kind") or "note")
        if kind not in UPDATE_KINDS:
            raise ValidationError("未知进展类型")

        def create(connection: sqlite3.Connection):
            if not connection.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
                raise NotFound("项目不存在")
            update_id, now = str(uuid4()), utc_now()
            connection.execute(
                "INSERT INTO updates(id, project_id, kind, text, created_at) VALUES (?, ?, ?, ?, ?)",
                (update_id, project_id, kind, text, now),
            )
            connection.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
            return update_id

        return self._mutate("add_update", expected_revision, create)

    def add_todo(self, project_id: str, payload: dict[str, Any], expected_revision: int | None = None) -> dict[str, Any]:
        title = short_text(payload.get("title"), field="待跟进事项", required=True)
        owner = short_text(payload.get("owner"), field="负责人")
        due_date = parse_date(payload.get("due_date"), field="截止日期")

        def create(connection: sqlite3.Connection):
            if not connection.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
                raise NotFound("项目不存在")
            todo_id, now = str(uuid4()), utc_now()
            connection.execute(
                """INSERT INTO todos(id, project_id, title, owner, due_date, done, done_at, created_at)
                VALUES (?, ?, ?, ?, ?, 0, '', ?)""",
                (todo_id, project_id, title, owner, due_date, now),
            )
            connection.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
            return todo_id

        return self._mutate("add_todo", expected_revision, create)

    def update_todo(self, todo_id: str, payload: dict[str, Any], expected_revision: int | None = None) -> dict[str, Any]:
        allowed: dict[str, Any] = {}
        if "title" in payload:
            allowed["title"] = short_text(payload.get("title"), field="待跟进事项", required=True)
        if "owner" in payload:
            allowed["owner"] = short_text(payload.get("owner"), field="负责人")
        if "due_date" in payload:
            allowed["due_date"] = parse_date(payload.get("due_date"), field="截止日期")
        if "done" in payload:
            allowed["done"] = int(bool(payload.get("done")))
            allowed["done_at"] = utc_now() if allowed["done"] else ""
        if not allowed:
            raise ValidationError("没有可更新的待跟进字段")

        def update(connection: sqlite3.Connection):
            row = connection.execute("SELECT project_id FROM todos WHERE id = ?", (todo_id,)).fetchone()
            if not row:
                raise NotFound("待跟进事项不存在")
            clauses = [f"{key} = ?" for key in allowed]
            connection.execute(
                f"UPDATE todos SET {', '.join(clauses)} WHERE id = ?",
                [*allowed.values(), todo_id],
            )
            connection.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (utc_now(), row["project_id"]))
            return todo_id

        return self._mutate("update_todo", expected_revision, update)

    def delete_todo(self, todo_id: str, expected_revision: int | None = None) -> dict[str, Any]:
        def delete(connection: sqlite3.Connection):
            result = connection.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
            if not result.rowcount:
                raise NotFound("待跟进事项不存在")
            return todo_id

        return self._mutate("delete_todo", expected_revision, delete)

    def seed_samples(self, expected_revision: int | None = None, *, force: bool = False) -> dict[str, Any]:
        current = date.today()
        samples = [
            ("订单结算服务重构", "公司项目", "进行中", "陈舟", -20, 5, 65, "完成灰度流量验证", ["后端", "示例"]),
            ("数据中台订单域接入", "公司项目", "阻塞", "林夏", -30, -2, 45, "确认上游字段口径", ["数据", "示例"]),
            ("移动端首屏性能优化", "公司项目", "进行中", "周屿", -14, 2, 70, "补齐低端机性能基线", ["性能", "示例"]),
            ("灰度发布平台上线", "公司项目", "待启动", "宋知", 2, 18, 10, "完成上线评审", ["平台", "示例"]),
            ("线上问题定位实战分享", "日常工作", "进行中", "陈舟", -7, 4, 55, "完成一次内部预讲", ["分享", "示例"]),
            ("季度技术汇报", "日常工作", "进行中", "林夏", -10, 7, 40, "收集各项目关键指标", ["汇报", "示例"]),
            ("告警值班与故障复盘", "日常工作", "暂停", "周屿", -5, 12, 35, "整理本周告警分类", ["运维", "示例"]),
            ("依赖升级与技术债清理", "日常工作", "进行中", "宋知", -25, 21, 30, "升级认证 SDK", ["技术债", "示例"]),
            ("服务监控小工具", "其他项目", "进行中", "陈舟", -12, 10, 60, "补齐通知渠道", ["工具", "示例"]),
            ("开源项目 issue 与 PR 维护", "其他项目", "进行中", "林夏", -30, 30, 50, "审阅两个待合并 PR", ["开源", "示例"]),
            ("技术笔记与博客整理", "其他项目", "已完成", "周屿", -20, -1, 100, "归档发布链接", ["内容", "示例"]),
            ("副业小程序原型", "其他项目", "待启动", "宋知", 5, 0, 0, "明确首版范围", ["原型", "示例"]),
        ]

        def seed(connection: sqlite3.Connection):
            count = connection.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
            seeded = self._meta(connection, "seeded_at", "")
            if (count and not force) or (seeded and not force):
                raise StoreError("已有项目或已经生成过示例数据")
            now = utc_now()
            for name, module, status, owner, start_delta, due_delta, progress, todo_title, tags in samples:
                project_id = str(uuid4())
                started = (current + timedelta(days=start_delta)).isoformat()
                due = "" if due_delta == 0 else (current + timedelta(days=due_delta)).isoformat()
                connection.execute(
                    """INSERT INTO projects(
                        id, name, module, status, owner, started_on, due_date, progress,
                        link, summary, tags_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?)""",
                    (
                        project_id, name, module, status, owner, started, due, progress,
                        f"用于展示{name}的项目管理流程。", json.dumps(tags, ensure_ascii=False), now, now,
                    ),
                )
                connection.execute(
                    """INSERT INTO todos(id, project_id, title, owner, due_date, done, done_at, created_at)
                    VALUES (?, ?, ?, ?, ?, 0, '', ?)""",
                    (str(uuid4()), project_id, todo_title, owner, due, now),
                )
                connection.execute(
                    "INSERT INTO updates(id, project_id, kind, text, created_at) VALUES (?, ?, 'progress', ?, ?)",
                    (str(uuid4()), project_id, f"当前整体进度 {progress}%，已完成首轮梳理。", now),
                )
            self._set_meta(connection, "seeded_at", now)
            return len(samples)

        return self._mutate("seed_samples", expected_revision, seed)

    def clear(self, expected_revision: int | None = None) -> dict[str, Any]:
        def clear_all(connection: sqlite3.Connection):
            count = connection.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
            connection.execute("DELETE FROM projects")
            return count

        return self._mutate("clear_projects", expected_revision, clear_all)

    def undo(self, operation_id: str, expected_revision: int | None = None) -> dict[str, Any]:
        with self.transaction() as connection:
            current = self._require_revision(connection, expected_revision)
            row = connection.execute("SELECT * FROM operations WHERE id = ?", (operation_id,)).fetchone()
            if not row:
                raise NotFound("撤销记录不存在")
            if row["undone_at"]:
                raise StoreError("该操作已经撤销")
            if int(row["committed_revision"]) != current:
                raise RevisionConflict("撤销后又发生了其他修改，无法安全撤销")
            before = json.loads(row["before_json"])
            self._restore_snapshot(connection, before)
            committed = self._bump(connection)
            connection.execute("UPDATE operations SET undone_at = ? WHERE id = ?", (utc_now(), operation_id))
            return {"revision": committed, "undone": operation_id}

    def create_plan(
        self,
        instruction: str,
        plan: dict[str, Any],
        source: str,
        base_revision: int,
    ) -> str:
        plan_id = str(uuid4())
        with self.transaction() as connection:
            self._require_revision(connection, base_revision)
            connection.execute(
                """INSERT INTO pending_plans(id, base_revision, instruction, plan_json, source, created_at)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (plan_id, base_revision, instruction, json.dumps(plan, ensure_ascii=False), source, utc_now()),
            )
        return plan_id

    def pending_plan(self, plan_id: str) -> dict[str, Any]:
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM pending_plans WHERE id = ?", (plan_id,)).fetchone()
            if not row:
                raise NotFound("变更计划不存在或已执行")
            item = dict(row)
            item["plan"] = json.loads(item.pop("plan_json"))
            return item

    def apply_plan(self, plan_id: str, expected_revision: int | None = None) -> dict[str, Any]:
        pending = self.pending_plan(plan_id)
        if expected_revision is None or int(pending["base_revision"]) != expected_revision:
            raise RevisionConflict("计划生成后项目数据已经变化，请重新解析并确认")
        plan = pending["plan"]

        def apply(connection: sqlite3.Connection):
            applied = 0
            for operation in plan.get("operations", [])[:20]:
                op = operation.get("op")
                if operation.get("skip"):
                    continue
                if op == "create_project":
                    values = normalize_project_input(operation.get("fields") or {})
                    project_id, now = str(uuid4()), utc_now()
                    connection.execute(
                        """INSERT INTO projects(
                            id, name, module, status, owner, started_on, due_date, progress,
                            link, summary, tags_json, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            project_id, values["name"], values["module"], values["status"], values["owner"],
                            values["started_on"], values["due_date"], values["progress"], values["link"],
                            values["summary"], json.dumps(values["tags"], ensure_ascii=False), now, now,
                        ),
                    )
                    applied += 1
                elif op == "update_project":
                    project_id = operation.get("project_id")
                    values = normalize_project_input(operation.get("fields") or {}, partial=True)
                    if project_id and values and connection.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
                        mapping = {"tags": "tags_json"}
                        clauses, params = [], []
                        for key, value in values.items():
                            clauses.append(f"{mapping.get(key, key)} = ?")
                            params.append(json.dumps(value, ensure_ascii=False) if key == "tags" else value)
                        clauses.append("updated_at = ?")
                        params.extend([utc_now(), project_id])
                        connection.execute(f"UPDATE projects SET {', '.join(clauses)} WHERE id = ?", params)
                        applied += 1
                elif op == "delete_project":
                    applied += int(connection.execute("DELETE FROM projects WHERE id = ?", (operation.get("project_id"),)).rowcount > 0)
                elif op == "add_todo":
                    project_id = operation.get("project_id")
                    fields = operation.get("fields") or {}
                    title = short_text(fields.get("title"), field="待跟进事项", required=True)
                    if connection.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
                        connection.execute(
                            """INSERT INTO todos(id, project_id, title, owner, due_date, done, done_at, created_at)
                            VALUES (?, ?, ?, ?, ?, 0, '', ?)""",
                            (
                                str(uuid4()), project_id, title,
                                short_text(fields.get("owner"), field="负责人"),
                                parse_date(fields.get("due_date"), field="截止日期"), utc_now(),
                            ),
                        )
                        applied += 1
                elif op == "add_update":
                    project_id = operation.get("project_id")
                    fields = operation.get("fields") or {}
                    content = short_text(fields.get("text"), field="进展内容", maximum=4000, required=True)
                    kind = fields.get("kind") if fields.get("kind") in UPDATE_KINDS else "note"
                    if connection.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
                        connection.execute(
                            "INSERT INTO updates(id, project_id, kind, text, created_at) VALUES (?, ?, ?, ?, ?)",
                            (str(uuid4()), project_id, kind, content, utc_now()),
                        )
                        applied += 1
                elif op == "complete_todo":
                    todo_id = operation.get("todo_id")
                    applied += int(
                        connection.execute(
                            "UPDATE todos SET done = 1, done_at = ? WHERE id = ? AND done = 0",
                            (utc_now(), todo_id),
                        ).rowcount > 0
                    )
            connection.execute("DELETE FROM pending_plans WHERE id = ?", (plan_id,))
            return applied

        changed = self._mutate("apply_ai_plan", expected_revision, apply)
        return {**changed, "applied": changed["result"]}

    def export_markdown(self) -> str:
        state = self.state()
        lines = ["# 项目总控台", "", f"导出修订：{state['revision']}", ""]
        for project in state["projects"]:
            lines.extend(
                [
                    f"## {project['name']}",
                    "",
                    f"- 模块：{project['module']}",
                    f"- 状态：{project['status']}",
                    f"- 负责人：{project['owner'] or '未指定'}",
                    f"- 进度：{project['progress']}%",
                    f"- 截止：{project['due_date'] or '未排期'}",
                    f"- 风险：{project['risk']['label']}（{project['risk']['reason']}）",
                    "",
                    project.get("summary") or "暂无说明。",
                    "",
                ],
            )
            open_todos = [todo for todo in project.get("todos", []) if not todo.get("done")]
            if open_todos:
                lines.append("待跟进：")
                lines.extend(f"- [ ] {todo['title']}（{todo.get('due_date') or '未排期'}）" for todo in open_todos)
                lines.append("")
        return "\n".join(lines)
