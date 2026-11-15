"""项目总控台 — QwenPaw PawApp backend.

The host mounts this router at ``/api/project-hub``. All mutations use an
expected revision; AI can only propose a reviewed plan and never writes the
database directly.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from qwenpaw.pawapp import PawApp

try:
    from qwenpaw.pawapp import get_ctx
except Exception:  # pragma: no cover - compatibility for old hosts
    def get_ctx():
        return None

from backend.domain import (
    PROJECT_STATUSES,
    UPDATE_KINDS,
    ValidationError,
    answer_question,
    normalize_project_input,
    parse_date,
    short_text,
)
from backend.store import NotFound, ProjectStore, RevisionConflict, StoreError

PLUGIN_ID = "project-hub"
PLUGIN_NAME = "项目总控台"
PLUGIN_VERSION = "0.1.0"
logger = logging.getLogger(__name__)

router = APIRouter()
STORE = ProjectStore()


class QuestionBody(BaseModel):
    question: str


class PlanBody(BaseModel):
    instruction: str
    revision: int


class ApplyPlanBody(BaseModel):
    plan_id: str
    revision: int


class UndoBody(BaseModel):
    operation_id: str
    revision: int


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, RevisionConflict):
        return HTTPException(409, str(exc))
    if isinstance(exc, NotFound):
        return HTTPException(404, str(exc))
    if isinstance(exc, (ValidationError, StoreError)):
        return HTTPException(400, str(exc))
    logger.exception("[project-hub] unexpected request failure")
    return HTTPException(500, "项目总控台处理请求失败")


def _revision(payload: dict[str, Any]) -> tuple[int | None, dict[str, Any]]:
    body = dict(payload or {})
    raw = body.pop("revision", None)
    if raw is None:
        return None, body
    try:
        return int(raw), body
    except (TypeError, ValueError) as exc:
        raise ValidationError("revision 必须是整数") from exc


@router.get("/status")
async def status():
    state = STORE.state()
    return {
        "ok": True,
        "plugin": PLUGIN_ID,
        "name": PLUGIN_NAME,
        "version": PLUGIN_VERSION,
        "database": "sqlite",
        "database_path": str(STORE.path),
        "schema_version": state["schema_version"],
        "revision": state["revision"],
        "project_count": state["summary"]["project_count"],
    }


@router.get("/state")
async def state():
    return STORE.state()


@router.post("/projects")
async def create_project(payload: dict[str, Any]):
    try:
        revision, fields = _revision(payload)
        return STORE.create_project(fields, revision)
    except Exception as exc:
        raise _error(exc) from exc


@router.patch("/projects/{project_id}")
async def update_project(project_id: str, payload: dict[str, Any]):
    try:
        revision, fields = _revision(payload)
        return STORE.update_project(project_id, fields, revision)
    except Exception as exc:
        raise _error(exc) from exc


@router.delete("/projects/{project_id}")
async def delete_project(project_id: str, revision: int = Query(...)):
    try:
        return STORE.delete_project(project_id, revision)
    except Exception as exc:
        raise _error(exc) from exc


@router.post("/projects/{project_id}/updates")
async def add_update(project_id: str, payload: dict[str, Any]):
    try:
        revision, fields = _revision(payload)
        return STORE.add_update(project_id, fields, revision)
    except Exception as exc:
        raise _error(exc) from exc


@router.post("/projects/{project_id}/todos")
async def add_todo(project_id: str, payload: dict[str, Any]):
    try:
        revision, fields = _revision(payload)
        return STORE.add_todo(project_id, fields, revision)
    except Exception as exc:
        raise _error(exc) from exc


@router.patch("/todos/{todo_id}")
async def update_todo(todo_id: str, payload: dict[str, Any]):
    try:
        revision, fields = _revision(payload)
        return STORE.update_todo(todo_id, fields, revision)
    except Exception as exc:
        raise _error(exc) from exc


@router.delete("/todos/{todo_id}")
async def delete_todo(todo_id: str, revision: int = Query(...)):
    try:
        return STORE.delete_todo(todo_id, revision)
    except Exception as exc:
        raise _error(exc) from exc


@router.post("/seed")
async def seed(payload: dict[str, Any]):
    try:
        revision, fields = _revision(payload)
        return STORE.seed_samples(revision, force=bool(fields.get("force")))
    except Exception as exc:
        raise _error(exc) from exc


@router.post("/clear")
async def clear(payload: dict[str, Any]):
    try:
        revision, _ = _revision(payload)
        return STORE.clear(revision)
    except Exception as exc:
        raise _error(exc) from exc


@router.post("/undo")
async def undo(payload: UndoBody):
    try:
        return STORE.undo(payload.operation_id, payload.revision)
    except Exception as exc:
        raise _error(exc) from exc


@router.post("/query")
async def query_projects(payload: QuestionBody):
    question = payload.question.strip()[:2000]
    if not question:
        raise HTTPException(400, "请输入问题")
    current = STORE.state()
    return {"answer": answer_question(question, current["projects"]), "revision": current["revision"]}


@router.get("/export")
async def export_markdown():
    return PlainTextResponse(
        STORE.export_markdown(),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="project-hub.md"'},
    )


def _report(kind: str, project_id: str = "") -> str:
    current = STORE.state()
    projects = current["projects"]
    if project_id:
        projects = [item for item in projects if item["id"] == project_id]
        if not projects:
            raise NotFound("项目不存在")
    if kind == "weekly":
        title = "项目周报"
        selected = [item for item in projects if item["status"] != "已完成"]
    elif kind == "risks":
        title = "项目风险清单"
        selected = [item for item in projects if item["risk"]["primary"] in {"overdue", "blocked", "urgent", "slipping"}]
    elif kind == "meeting":
        title = "项目会议纪要骨架"
        selected = projects
    elif kind == "status":
        title = "项目状态汇报"
        selected = projects
    else:
        raise ValidationError("未知报告类型")

    lines = [f"# {title}", "", f"> 数据修订：{current['revision']}｜生成日期：{date.today().isoformat()}", ""]
    if not selected:
        return "\n".join(lines + ["当前范围内没有符合条件的项目。"])
    for item in selected:
        lines.extend(
            [
                f"## {item['name']}",
                "",
                f"- 模块/状态：{item['module']} / {item['status']}",
                f"- 负责人：{item['owner'] or '未指定'}",
                f"- 进度/截止：{item['progress']}% / {item['due_date'] or '未排期'}",
                f"- 风险：{item['risk']['label']}；{item['risk']['reason']}",
            ],
        )
        if kind == "meeting":
            lines.extend(["- 本次结论：", "- 待确认事项：", "- 下一步行动："])
        elif item.get("updates"):
            lines.append(f"- 最新进展：{item['updates'][0]['text']}")
        todos = [todo for todo in item.get("todos", []) if not todo.get("done")]
        if todos:
            lines.append("- 待跟进：" + "；".join(todo["title"] for todo in todos[:5]))
        lines.append("")
    return "\n".join(lines)


@router.get("/reports/{kind}")
async def report(kind: str, project_id: str = ""):
    try:
        return PlainTextResponse(_report(kind, project_id), media_type="text/markdown; charset=utf-8")
    except Exception as exc:
        raise _error(exc) from exc


def _extract_json(text: str) -> dict[str, Any]:
    raw = str(text or "")
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw)
    body = fenced.group(1) if fenced else raw
    start, end = body.find("{"), body.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("模型没有返回 JSON")
    value = json.loads(body[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("模型计划必须是对象")
    return value


def _match_project(reference: Any, projects: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str]:
    text = str(reference or "").strip().lower()
    if not text:
        return None, "缺少项目名称或 ID"
    direct = [item for item in projects if item["id"].lower() == text or item["name"].strip().lower() == text]
    if len(direct) == 1:
        return direct[0], ""
    contains = [item for item in projects if text in item["name"].lower() or item["name"].lower() in text]
    if len(contains) == 1:
        return contains[0], ""
    if len(contains) > 1:
        return None, f"项目匹配不唯一：{reference}"
    return None, f"找不到项目：{reference}"


def _normalize_plan(raw: dict[str, Any], projects: list[dict[str, Any]], instruction: str) -> dict[str, Any]:
    if raw.get("intent") == "query":
        return {
            "intent": "query",
            "reply": short_text(raw.get("reply") or answer_question(instruction, projects), field="查询结果", maximum=8000),
            "operations": [],
            "warnings": [],
        }
    operations: list[dict[str, Any]] = []
    warnings: list[str] = []
    allowed = {"create_project", "update_project", "delete_project", "add_todo", "complete_todo", "add_update"}
    for raw_op in list(raw.get("operations") or [])[:20]:
        if not isinstance(raw_op, dict) or raw_op.get("op") not in allowed:
            warnings.append("跳过未知操作")
            continue
        op = raw_op["op"]
        fields = raw_op.get("fields") if isinstance(raw_op.get("fields"), dict) else {}
        normalized: dict[str, Any] = {"op": op, "fields": {}}
        project = None
        if op != "create_project":
            project, reason = _match_project(raw_op.get("project_id") or raw_op.get("project"), projects)
            if not project:
                warnings.append(reason)
                continue
            normalized["project_id"] = project["id"]
            normalized["project_name"] = project["name"]
        if op == "create_project":
            normalized["fields"] = normalize_project_input(fields)
            normalized["preview"] = f"新增项目「{normalized['fields']['name']}」"
        elif op == "update_project":
            normalized["fields"] = normalize_project_input(fields, partial=True)
            if not normalized["fields"]:
                warnings.append(f"{project['name']} 没有可更新字段")
                continue
            labels = {"name": "名称", "module": "模块", "status": "状态", "owner": "负责人", "started_on": "开始日期", "due_date": "截止日期", "progress": "进度", "link": "链接", "summary": "说明", "tags": "标签"}
            changes = "、".join(f"{labels.get(key, key)}→{value}" for key, value in normalized["fields"].items())
            normalized["preview"] = f"更新「{project['name']}」：{changes}"
        elif op == "delete_project":
            normalized["preview"] = f"删除项目「{project['name']}」"
        elif op == "add_todo":
            normalized["fields"] = {
                "title": short_text(fields.get("title"), field="待跟进事项", required=True),
                "owner": short_text(fields.get("owner"), field="负责人"),
                "due_date": parse_date(fields.get("due_date"), field="截止日期"),
            }
            normalized["preview"] = f"给「{project['name']}」新增待跟进：{normalized['fields']['title']}"
        elif op == "add_update":
            kind = fields.get("kind") if fields.get("kind") in UPDATE_KINDS else "note"
            normalized["fields"] = {
                "kind": kind,
                "text": short_text(fields.get("text"), field="进展内容", maximum=4000, required=True),
            }
            normalized["preview"] = f"给「{project['name']}」追加进展：{normalized['fields']['text']}"
        elif op == "complete_todo":
            todos = [todo for todo in project.get("todos", []) if not todo.get("done")]
            reference = str(raw_op.get("todo_id") or fields.get("title") or "").strip().lower()
            matched = [todo for todo in todos if todo["id"].lower() == reference or todo["title"].lower() == reference]
            if not matched:
                matched = [todo for todo in todos if reference and reference in todo["title"].lower()]
            if len(matched) != 1:
                warnings.append(f"无法唯一匹配「{project['name']}」的待跟进事项")
                continue
            normalized["todo_id"] = matched[0]["id"]
            normalized["preview"] = f"完成「{project['name']}」的待跟进：{matched[0]['title']}"
        operations.append(normalized)
    return {"intent": "mutate", "operations": operations, "warnings": warnings}


def _local_plan(instruction: str, projects: list[dict[str, Any]]) -> dict[str, Any]:
    text = instruction.strip()
    if any(word in text for word in ("哪些", "什么", "多少", "情况", "风险", "到期", "逾期")) and not any(
        word in text for word in ("新增", "修改", "改到", "调到", "删除", "删掉", "加一条", "完成待办")
    ):
        return {"intent": "query", "reply": answer_question(text, projects), "operations": []}

    create = re.search(r"新增项目[：:]?\s*([^，,。]+)", text)
    if create:
        fields: dict[str, Any] = {"name": create.group(1).strip()}
        module = re.search(r"放到([^，,。]+?)(?:模块|，|,|$)", text)
        if module:
            fields["module"] = module.group(1).strip()
        due = re.search(r"(?:截止|ddl|DDL)(?:到|为)?\s*(\d{4}-\d{2}-\d{2})", text)
        if due:
            fields["due_date"] = due.group(1)
        return {"intent": "mutate", "operations": [{"op": "create_project", "fields": fields}]}

    for project in projects:
        if project["name"] not in text:
            continue
        if re.search(r"(?:删除|删掉)", text):
            return {"intent": "mutate", "operations": [{"op": "delete_project", "project": project["name"]}]}
        todo = re.search(r"(?:加一条待跟进|新增待办)[：:]?\s*(.+?)(?:，|,|。|$)", text)
        if todo:
            return {
                "intent": "mutate",
                "operations": [{"op": "add_todo", "project": project["name"], "fields": {"title": todo.group(1).strip()}}],
            }
        fields = {}
        progress = re.search(r"进度(?:调到|改为|到)?\s*(\d{1,3})%?", text)
        if progress:
            fields["progress"] = int(progress.group(1))
        due = re.search(r"(?:ddl|DDL|截止日期?)(?:改到|改为|到)?\s*(\d{4}-\d{2}-\d{2})", text)
        if due:
            fields["due_date"] = due.group(1)
        status = next((value for value in PROJECT_STATUSES if value in text), None)
        if status and "状态" in text:
            fields["status"] = status
        if fields:
            return {"intent": "mutate", "operations": [{"op": "update_project", "project": project["name"], "fields": fields}]}
    return {"intent": "query", "reply": answer_question(text, projects), "operations": []}


async def _model_plan(ctx: Any, instruction: str, projects: list[dict[str, Any]]) -> dict[str, Any]:
    if ctx is None or not hasattr(ctx, "chat"):
        raise RuntimeError("宿主模型不可用")
    lowered = instruction.lower()
    candidates = [item for item in projects if item["name"].lower() in lowered]
    if not candidates:
        tokens = {part for part in re.split(r"\s+|[，,。；;：:]", lowered) if len(part) >= 2}
        candidates = [item for item in projects if any(token in item["name"].lower() for token in tokens)]
    candidates = (candidates or projects)[:80]
    snapshot = [
        {
            "id": item["id"],
            "name": item["name"],
            "module": item["module"],
            "status": item["status"],
            "owner": item["owner"],
            "progress": item["progress"],
            "due_date": item["due_date"],
            "open_todos": [{"id": todo["id"], "title": todo["title"]} for todo in item.get("todos", []) if not todo.get("done")][:8],
        }
        for item in candidates
    ]
    prompt = f"""你是项目数据变更计划编译器。只输出 JSON，不要解释，也不要调用任何工具。
允许的输出：
1. 查询：{{"intent":"query","reply":"简短答案","operations":[]}}
2. 修改：{{"intent":"mutate","operations":[...]}}
允许的 op：create_project、update_project、delete_project、add_todo、complete_todo、add_update。
修改已有项目时用 project 字段填写快照中的项目名或 id；字段名使用 name/module/status/owner/started_on/due_date/progress/link/summary/tags。
日期必须为 YYYY-MM-DD。一次最多 20 个操作。不要猜测快照中不存在的项目。

今天：{date.today().isoformat()}
候选项目：{json.dumps(snapshot, ensure_ascii=False)}
用户指令：{instruction}
"""
    reply = await ctx.chat(prompt, session_id="pawapp:project-hub:planner")
    return _extract_json(reply.text)


@router.post("/ai/plan")
async def plan_change(payload: PlanBody, ctx=Depends(get_ctx)):
    instruction = payload.instruction.strip()[:2000]
    if not instruction:
        raise HTTPException(400, "请输入要执行的指令")
    current = STORE.state()
    if payload.revision != current["revision"]:
        raise HTTPException(409, "项目数据已经更新，请重新加载后再解析")
    source = "llm"
    reason = ""
    try:
        raw = await _model_plan(ctx, instruction, current["projects"])
    except Exception as exc:  # model failure must never block local operation
        logger.info("[project-hub] model plan fallback: %s", exc)
        raw = _local_plan(instruction, current["projects"])
        source = "rules"
        reason = str(exc)
    try:
        plan = _normalize_plan(raw, current["projects"], instruction)
        plan_id = STORE.create_plan(instruction, plan, source, payload.revision)
        return {"plan_id": plan_id, "source": source, "reason": reason, "revision": payload.revision, "plan": plan}
    except Exception as exc:
        raise _error(exc) from exc


@router.post("/ai/apply")
async def apply_plan(payload: ApplyPlanBody):
    try:
        return STORE.apply_plan(payload.plan_id, payload.revision)
    except Exception as exc:
        raise _error(exc) from exc


app = PawApp(name=PLUGIN_NAME, app_id=PLUGIN_ID)
app.include_router(router)


def _tool_text(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}]}


@app.tool(
    "project_hub_summary",
    description="读取项目总控台的项目总数、风险、到期与待跟进摘要。",
    icon="🧭",
    tool_type="internal",
)
async def project_hub_summary():
    current = STORE.state()
    data = current["summary"]
    text = (
        f"项目共 {data['project_count']} 个，活跃 {data['active_count']} 个；"
        f"需关注 {data['attention_count']} 个，逾期 {data['overdue_count']} 个；"
        f"未完成待跟进 {data['open_todo_count']} 项，本周到期 {data['due_this_week_count']} 个。"
    )
    return _tool_text(text)


@app.tool(
    "project_hub_query",
    description="用自然语言查询项目总控台中的项目风险、进度、到期和待跟进。",
    icon="🔎",
    tool_type="internal",
    target_param="question",
)
async def project_hub_query(question: str):
    current = STORE.state()
    return _tool_text(answer_question(question, current["projects"]))


plugin = app
