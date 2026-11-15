"""Pure project-domain rules shared by API responses and tests."""

from __future__ import annotations

import calendar
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

PROJECT_STATUSES = ("进行中", "待启动", "阻塞", "暂停", "已完成")
UPDATE_KINDS = ("note", "progress", "blocker", "decision")
RISK_ORDER = {
    "overdue": 0,
    "blocked": 1,
    "urgent": 2,
    "slipping": 3,
    "soon": 4,
    "unscheduled": 5,
    "normal": 6,
    "done": 7,
}
RISK_LABELS = {
    "overdue": "已逾期",
    "blocked": "阻塞",
    "urgent": "紧急",
    "slipping": "进度风险",
    "soon": "临近",
    "unscheduled": "未排期",
    "normal": "正常",
    "done": "已完成",
}


class ValidationError(ValueError):
    """Raised when user-controlled domain input is invalid."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def today_iso() -> str:
    return date.today().isoformat()


def parse_date(value: Any, *, field: str = "日期", optional: bool = True) -> str:
    text = str(value or "").strip()
    if not text and optional:
        return ""
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValidationError(f"{field}必须是 YYYY-MM-DD 格式") from exc


def short_text(value: Any, *, field: str, maximum: int = 200, required: bool = False) -> str:
    text = str(value or "").strip()
    if required and not text:
        raise ValidationError(f"{field}不能为空")
    if len(text) > maximum:
        raise ValidationError(f"{field}不能超过 {maximum} 个字符")
    return text


def progress_value(value: Any) -> int:
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError) as exc:
        raise ValidationError("进度必须是 0–100 的数字") from exc
    if not 0 <= number <= 100:
        raise ValidationError("进度必须在 0–100 之间")
    return number


def normalize_tags(value: Any) -> list[str]:
    if isinstance(value, str):
        values = re.split(r"[,，]", value)
    elif isinstance(value, list):
        values = value
    else:
        values = []
    tags: list[str] = []
    for item in values:
        tag = str(item or "").strip()[:40]
        if tag and tag not in tags:
            tags.append(tag)
        if len(tags) == 20:
            break
    return tags


def normalize_project_input(payload: dict[str, Any], *, partial: bool = False) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValidationError("项目数据必须是对象")
    out: dict[str, Any] = {}
    fields = set(payload)

    def include(name: str) -> bool:
        return not partial or name in fields

    if include("name"):
        out["name"] = short_text(payload.get("name"), field="项目名称", required=True)
    if include("module"):
        out["module"] = short_text(payload.get("module") or "其他项目", field="模块", required=True)
    if include("status"):
        status = short_text(payload.get("status") or "进行中", field="状态", required=True)
        if status not in PROJECT_STATUSES:
            raise ValidationError(f"未知状态：{status}")
        out["status"] = status
    if include("owner"):
        out["owner"] = short_text(payload.get("owner"), field="负责人")
    if include("started_on"):
        out["started_on"] = parse_date(payload.get("started_on"), field="开始日期")
    if include("due_date"):
        out["due_date"] = parse_date(payload.get("due_date"), field="截止日期")
    if include("progress"):
        out["progress"] = progress_value(payload.get("progress", 0))
    if include("link"):
        out["link"] = short_text(payload.get("link"), field="链接", maximum=500)
    if include("summary"):
        out["summary"] = short_text(payload.get("summary"), field="说明", maximum=4000)
    if include("tags"):
        out["tags"] = normalize_tags(payload.get("tags"))

    if not partial:
        out.setdefault("module", "其他项目")
        out.setdefault("status", "进行中")
        out.setdefault("owner", "")
        out.setdefault("started_on", "")
        out.setdefault("due_date", "")
        out.setdefault("progress", 0)
        out.setdefault("link", "")
        out.setdefault("summary", "")
        out.setdefault("tags", [])
    return out


def _date_or_none(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


@dataclass(frozen=True)
class Risk:
    primary: str
    label: str
    signals: tuple[str, ...]
    days_left: int | None
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "primary": self.primary,
            "label": self.label,
            "signals": list(self.signals),
            "days_left": self.days_left,
            "reason": self.reason,
            "rank": RISK_ORDER[self.primary],
        }


def project_risk(project: dict[str, Any], today: date | None = None) -> Risk:
    """Return a primary risk plus all independent signals.

    Unlike the reference project, overdue and blocked may coexist. The most
    urgent signal is selected as primary while the UI can display both.
    """

    current = today or date.today()
    due = _date_or_none(project.get("due_date"))
    started = _date_or_none(project.get("started_on"))
    status = str(project.get("status") or "进行中")
    progress = int(project.get("progress") or 0)
    signals: list[str] = []
    days_left = (due - current).days if due else None

    if status == "已完成":
        return Risk("done", RISK_LABELS["done"], ("done",), days_left, "项目已完成")
    if due and current > due:
        signals.append("overdue")
    if status == "阻塞":
        signals.append("blocked")
    if due and 0 <= (due - current).days <= 3:
        signals.append("urgent")
    if started and due and started < due and started <= current <= due:
        elapsed = (current - started).days
        total = max(1, (due - started).days)
        expected = round(elapsed / total * 100)
        if expected - progress >= 30:
            signals.append("slipping")
    if due and 3 < (due - current).days <= 7:
        signals.append("soon")
    if not due:
        signals.append("unscheduled")
    if not signals:
        signals.append("normal")

    primary = min(signals, key=lambda key: RISK_ORDER[key])
    if primary == "overdue":
        reason = f"截止日期已过去 {abs(days_left or 0)} 天"
    elif primary == "blocked":
        reason = "项目当前处于阻塞状态"
    elif primary == "urgent":
        reason = f"距离截止日期仅剩 {days_left} 天"
    elif primary == "slipping":
        reason = "时间进度明显快于实际进度"
    elif primary == "soon":
        reason = f"将在 {days_left} 天内到期"
    elif primary == "unscheduled":
        reason = "尚未设置截止日期"
    else:
        reason = "进度与排期暂未发现明显风险"
    return Risk(primary, RISK_LABELS[primary], tuple(signals), days_left, reason)


def enrich_project(project: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    item = dict(project)
    tags = item.get("tags")
    if isinstance(tags, str):
        try:
            item["tags"] = json.loads(tags)
        except json.JSONDecodeError:
            item["tags"] = []
    item["risk"] = project_risk(item, today).as_dict()
    item["open_todo_count"] = sum(1 for todo in item.get("todos", []) if not todo.get("done"))
    return item


def summary(projects: Iterable[dict[str, Any]], today: date | None = None) -> dict[str, Any]:
    current = today or date.today()
    items = [enrich_project(item, current) for item in projects]
    active = [item for item in items if item.get("status") != "已完成"]
    week_end = current + timedelta(days=6 - current.weekday())
    attention = {"overdue", "blocked", "urgent", "slipping"}
    return {
        "project_count": len(items),
        "active_count": len(active),
        "attention_count": sum(1 for item in items if item["risk"]["primary"] in attention),
        "overdue_count": sum(1 for item in items if "overdue" in item["risk"]["signals"]),
        "open_todo_count": sum(item["open_todo_count"] for item in items),
        "due_this_week_count": sum(
            1
            for item in active
            if (due := _date_or_none(item.get("due_date"))) and current <= due <= week_end
        ),
        "average_progress": round(sum(int(item.get("progress") or 0) for item in active) / len(active)) if active else 0,
        "unscheduled_count": sum(1 for item in active if not item.get("due_date")),
    }


def sort_projects(projects: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        (enrich_project(item) for item in projects),
        key=lambda item: (
            item["risk"]["rank"],
            item["risk"]["days_left"] if item["risk"]["days_left"] is not None else 10**6,
            str(item.get("name") or ""),
        ),
    )


def answer_question(question: str, projects: list[dict[str, Any]]) -> str:
    """Deterministic local answers used when no model is needed or available."""

    text = str(question or "").strip().lower()
    enriched = sort_projects(projects)
    if not text:
        return "请输入要查询的问题。"

    matched = [item for item in enriched if str(item.get("name", "")).lower() in text]
    if matched:
        item = matched[0]
        return (
            f"{item['name']}：{item.get('status')}，进度 {item.get('progress')}%，"
            f"风险为{item['risk']['label']}，未完成待跟进 {item['open_todo_count']} 项。"
        )

    if any(word in text for word in ("逾期", "过期")):
        selected = [item for item in enriched if "overdue" in item["risk"]["signals"]]
        title = "已逾期项目"
    elif any(word in text for word in ("阻塞", "卡住")):
        selected = [item for item in enriched if "blocked" in item["risk"]["signals"]]
        title = "阻塞项目"
    elif any(word in text for word in ("待办", "跟进", "todo")):
        selected = [item for item in enriched if item["open_todo_count"]]
        title = "有待跟进的项目"
    elif any(word in text for word in ("本周", "这周", "到期")):
        current = date.today()
        end = current + timedelta(days=6 - current.weekday())
        selected = [
            item for item in enriched
            if (due := _date_or_none(item.get("due_date"))) and current <= due <= end
        ]
        title = "本周到期项目"
    else:
        selected = [item for item in enriched if item["risk"]["primary"] in {"overdue", "blocked", "urgent", "slipping"}]
        title = "需要关注的项目"

    if not selected:
        return f"当前没有{title}。"
    lines = [f"{title}共 {len(selected)} 个："]
    for item in selected[:12]:
        lines.append(f"- {item['name']}｜{item['risk']['label']}｜进度 {item.get('progress')}%｜截止 {item.get('due_date') or '未排期'}")
    return "\n".join(lines)


def month_bounds(day: date) -> tuple[str, str]:
    last = calendar.monthrange(day.year, day.month)[1]
    return date(day.year, day.month, 1).isoformat(), date(day.year, day.month, last).isoformat()
