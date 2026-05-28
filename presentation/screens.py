"""Pure screen descriptors — no DB calls, no side effects.

Both the bot (InlineKeyboardBuilder) and the mini-app (JSON API) use these
to determine what text to show and which actions are available.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from config import TEACHERS
from db.models import TicketStatus, UserRole

PAGE_SIZE = 6


@dataclass
class Action:
    id: str
    label: str


_STATUS = {
    "new":                    "🆕 Новый",
    "in_progress":            "🔄 В работе",
    "awaiting_clarification": "❓ Ожидает уточнения",
    "assigned":               "📅 Консультация назначена",
    "closed":                 "✅ Закрыт",
}

_ACTION = {
    "accept": "✅ Принять в работу",
    "answer": "💬 Ответить",
    "clarify": "❓ Запросить уточнение",
    "clarify_answer": "💬 Ответить на уточнение",
    "consultation_offer": "📅 Предложить консультацию",
    "consultation_choose": "📅 Выбрать слот",
    "consultation_close_now": "✅ Закрыть консультацию",
    "close":  "🔒 Закрыть",
    "rate_helpful": "Полезно",
    "rate_not_helpful": "Не полезно",
}

_VERB = {
    "created":        "Создан",
    "status_changed": "Статус изменён",
    "answer":         "Ответ",
    "clarification_requested": "Запрошено уточнение",
    "clarification_answered": "Ответ на уточнение",
    "consultation_offered": "Предложена консультация",
    "consultation_chosen": "Выбран слот консультации",
    "reassigned": "Переназначено",
}


def teacher_name(dir_id: str) -> str:
    for t in TEACHERS:
        if t.dir_id == dir_id:
            return t.name
    return dir_id


def _status_str(status) -> str:
    v = status.value if hasattr(status, "value") else str(status)
    return _STATUS.get(v, v)


def ticket_actions(status, role: UserRole) -> list[Action]:
    """Actions available for this ticket status + role combination."""
    v = status.value if hasattr(status, "value") else str(status)
    if role == UserRole.teacher:
        if v == "new":
            return [Action("accept", _ACTION["accept"])]
        if v in ("in_progress", "assigned"):
            actions = [
                Action("answer", _ACTION["answer"]),
                Action("clarify", _ACTION["clarify"]),
                Action("consultation_offer", _ACTION["consultation_offer"]),
                Action("close", _ACTION["close"]),
            ]
            if v == "assigned":
                actions.insert(-1, Action("consultation_close_now", _ACTION["consultation_close_now"]))
            return actions
        if v == "awaiting_clarification":
            return [Action("answer", _ACTION["answer"]), Action("close", _ACTION["close"])]
    if role == UserRole.student:
        if v == "awaiting_clarification":
            return [Action("clarify_answer", _ACTION["clarify_answer"])]
        if v == "assigned":
            return [Action("consultation_choose", _ACTION["consultation_choose"])]
        if v == "closed":
            return [
                Action("rate_helpful", _ACTION["rate_helpful"]),
                Action("rate_not_helpful", _ACTION["rate_not_helpful"]),
            ]
    return []


def _fmt(ts) -> str:
    if isinstance(ts, str):
        try:
            ts = datetime.fromisoformat(ts)
        except ValueError:
            return str(ts)
    return ts.strftime("%d.%m %H:%M")


def ticket_card_text(ticket, history: list) -> str:
    tname = teacher_name(ticket.teacher_dir_id)
    text = ticket.text
    if len(text) > 300:
        text = text[:300] + "…"

    lines = [
        f"**{ticket.number}**",
        f"Преподаватель: {tname}",
        f"Категория: {ticket.category}",
        f"Статус: {_status_str(ticket.status)}",
        "",
        text,
    ]

    recent = history[-3:]
    if recent:
        lines += ["", "**История:**"]
        for h in recent:
            verb = _VERB.get(h.action, h.action)
            detail = f" — {h.detail}" if h.detail else ""
            lines.append(f"• {_fmt(h.ts)} {verb}{detail}")
        if len(history) > 3:
            lines.append(f"_…и ещё {len(history) - 3}_")

    return "\n".join(lines)


def ticket_list_item(ticket) -> str:
    return (
        f"{ticket.number} · {ticket.category} · "
        f"{teacher_name(ticket.teacher_dir_id)} · {_status_str(ticket.status)}"
    )


def page_slice(items: list, page: int) -> tuple[list, int, int]:
    """Returns (items_on_page, clamped_page, total_pages)."""
    total = len(items)
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    start = page * PAGE_SIZE
    return items[start : start + PAGE_SIZE], page, total_pages
