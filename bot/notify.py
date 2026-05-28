"""Shared notification helpers — used by both API routes and bot handlers."""
from __future__ import annotations

import json
import logging

from maxapi.enums.parse_mode import ParseMode
from maxapi.types.attachments.buttons.callback_button import CallbackButton
from maxapi.types.attachments.buttons.open_app_button import OpenAppButton
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder

from bot.instance import bot
from config import settings
from db.models import PendingNotification

log = logging.getLogger(__name__)
MD = ParseMode.MARKDOWN


def _ticket_kb(ticket_id: int, include_rating: bool = False) -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    if include_rating:
        kb.row(
            CallbackButton(text="Полезно", payload=f"t:rate:{ticket_id}:helpful"),
            CallbackButton(text="Не полезно", payload=f"t:rate:{ticket_id}:not_helpful"),
        )
    kb.row(CallbackButton(text="Открыть тикет", payload=f"t:open:{ticket_id}"))
    kb.row(OpenAppButton(
        text="В мини-приложении",
        web_app=settings.BOT_USERNAME,
        payload=f"ticket-{ticket_id}",
    ))
    return kb


async def notify_student(session, ticket, text: str, include_rating: bool = False) -> None:
    kb = _ticket_kb(ticket.id, include_rating=include_rating)
    try:
        await bot.send_message(
            user_id=ticket.student_id,
            text=text,
            attachments=[kb.as_markup()],
            parse_mode=MD,
        )
    except Exception as exc:
        log.warning("Cannot notify student %s: %s — queuing", ticket.student_id, exc)
        session.add(PendingNotification(
            target_user_id=ticket.student_id,
            payload=json.dumps(
                {"text": text, "ticket_id": ticket.id, "include_rating": include_rating},
                ensure_ascii=False,
            ),
        ))
        await session.flush()


async def notify_student_consultation(session, ticket, slots: list[str]) -> None:
    text = f"**Предложены слоты консультации по обращению {ticket.number}**\n\nВыберите удобное время:"
    kb = InlineKeyboardBuilder()
    for i, slot in enumerate(slots):
        kb.row(CallbackButton(text=slot, payload=f"t:cchoose:{ticket.id}:{i}"))
    kb.row(CallbackButton(text="Открыть тикет", payload=f"t:open:{ticket.id}"))
    kb.row(OpenAppButton(
        text="В мини-приложении",
        web_app=settings.BOT_USERNAME,
        payload=f"ticket-{ticket.id}",
    ))
    try:
        await bot.send_message(
            user_id=ticket.student_id,
            text=text,
            attachments=[kb.as_markup()],
            parse_mode=MD,
        )
    except Exception as exc:
        log.warning("Cannot notify student %s: %s — queuing", ticket.student_id, exc)
        session.add(PendingNotification(
            target_user_id=ticket.student_id,
            payload=json.dumps({"text": text, "ticket_id": ticket.id}, ensure_ascii=False),
        ))
        await session.flush()


async def notify_teacher(session, ticket, student_name: str, teacher) -> None:
    if teacher.user_id is None:
        return
    text = (
        f"**Новое обращение {ticket.number}**\n\n"
        f"От: {student_name}\n"
        f"Категория: {ticket.category}\n\n"
        f"{ticket.text[:300]}{'…' if len(ticket.text) > 300 else ''}"
    )
    kb = _ticket_kb(ticket.id)
    try:
        await bot.send_message(
            user_id=teacher.user_id,
            text=text,
            attachments=[kb.as_markup()],
            parse_mode=MD,
        )
    except Exception as exc:
        log.warning("Cannot notify teacher %s: %s — queuing", teacher.user_id, exc)
        session.add(PendingNotification(
            target_user_id=teacher.user_id,
            payload=json.dumps({"text": text, "ticket_id": ticket.id}, ensure_ascii=False),
        ))
        await session.flush()


async def notify_new_chat_message(session, ticket, sender_name: str, sender_role: str, text: str) -> None:
    preview = text[:120] + ("…" if len(text) > 120 else "")
    msg_text = (
        f"💬 **Новое сообщение** в обращении {ticket.number}\n\n"
        f"От: {sender_name}\n{preview}"
    )
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="Открыть чат", payload=f"t:chat:{ticket.id}"))
    kb.row(OpenAppButton(
        text="В мини-приложении",
        web_app=settings.BOT_USERNAME,
        payload=f"ticket-{ticket.id}",
    ))

    if sender_role == "student":
        target_user_id = ticket.teacher_user_id
    else:
        target_user_id = ticket.student_id

    if target_user_id is None:
        return

    try:
        await bot.send_message(
            user_id=target_user_id,
            text=msg_text,
            attachments=[kb.as_markup()],
            parse_mode=MD,
        )
    except Exception as exc:
        log.warning("Cannot notify %s for chat message: %s — queuing", target_user_id, exc)
        session.add(PendingNotification(
            target_user_id=target_user_id,
            payload=json.dumps({"text": msg_text, "ticket_id": ticket.id}, ensure_ascii=False),
        ))
        await session.flush()


async def notify_teacher_message(session, ticket, teacher_user_id: int | None, text: str) -> None:
    if teacher_user_id is None:
        return
    kb = _ticket_kb(ticket.id)
    try:
        await bot.send_message(
            user_id=teacher_user_id,
            text=text,
            attachments=[kb.as_markup()],
            parse_mode=MD,
        )
    except Exception as exc:
        log.warning("Cannot notify teacher %s: %s — queuing", teacher_user_id, exc)
        session.add(PendingNotification(
            target_user_id=teacher_user_id,
            payload=json.dumps({"text": text, "ticket_id": ticket.id}, ensure_ascii=False),
        ))
        await session.flush()
