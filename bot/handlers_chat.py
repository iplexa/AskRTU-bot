"""Chat screen in bot — view messages and send replies."""
from __future__ import annotations

import logging

from maxapi import F
from maxapi.context.base import BaseContext
from maxapi.dispatcher import Router
from maxapi.enums.parse_mode import ParseMode
from maxapi.types.attachments.buttons.callback_button import CallbackButton
from maxapi.types.updates.message_callback import MessageCallback
from maxapi.types.updates.message_created import MessageCreated
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder

from api.chat_service import ChatError, get_messages, mark_read, send_message
from bot.instance import dp
from bot.notify import notify_new_chat_message
from bot.states import ChatMessage
from db.engine import async_session_factory
from db.models import TicketStatus, UserRole
from db.repo import get_ticket, get_user

log = logging.getLogger(__name__)
router = Router()
MD = ParseMode.MARKDOWN

_PAGE = 8  # messages shown per screen


def _cancel_chat_kb(ticket_id: int) -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="✕ Отменить", payload=f"fsm:cancel:chat:{ticket_id}"))
    return kb


def _fmt_ts(ts) -> str:
    if hasattr(ts, "strftime"):
        return ts.strftime("%d.%m %H:%M")
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(ts)).strftime("%d.%m %H:%M")
    except Exception:
        return str(ts)


def _msg_line(msg, viewer_id: int) -> str:
    author = "Вы" if msg.sender_user_id == viewer_id else (
        "Преподаватель" if msg.sender_role == "teacher" else "Студент"
    )
    preview = msg.text if len(msg.text) <= 200 else msg.text[:200] + "…"
    return f"**[{author}]** {_fmt_ts(msg.created_at)}\n{preview}"


async def _chat_screen(ticket_id: int, user_id: int, before_id: int | None = None):
    """Returns (text, kb) or None if access denied."""
    async with async_session_factory() as session:
        async with session.begin():
            user = await get_user(session, user_id)
            role = user.role if user else UserRole.student
            ticket = await get_ticket(session, ticket_id)
            if ticket is None:
                return None
            if role == UserRole.student and ticket.student_id != user_id:
                return None
            if role == UserRole.teacher and ticket.teacher_user_id != user_id:
                return None

            msgs = await get_messages(session, ticket_id, limit=_PAGE + 1, before_id=before_id)
            has_more = len(msgs) > _PAGE
            if has_more:
                msgs = msgs[1:]  # keep the _PAGE newest

            if msgs:
                await mark_read(session, user_id, ticket_id, msgs[-1].id)

            can_write = ticket.status != TicketStatus.closed
            number = ticket.number

    if not msgs:
        body = "_Сообщений пока нет_"
    else:
        body = "\n\n".join(_msg_line(m, user_id) for m in msgs)

    text = f"**💬 Чат — {number}**\n\n{body}"

    kb = InlineKeyboardBuilder()
    if can_write:
        kb.row(CallbackButton(text="✏️ Написать", payload=f"t:chat:write:{ticket_id}"))
    kb.row(CallbackButton(text="🔄 Обновить", payload=f"t:chat:{ticket_id}"))
    if has_more:
        kb.row(CallbackButton(text="⬆ Показать ещё", payload=f"t:chat:more:{ticket_id}:{msgs[0].id}"))
    kb.row(
        CallbackButton(text="← Назад", payload=f"t:open:{ticket_id}"),
        CallbackButton(text="🏠 Меню", payload="menu:home"),
    )
    return text, kb


@router.message_callback(F.callback.payload.startswith("t:chat:"))
async def on_chat(event: MessageCallback, context: BaseContext) -> None:
    payload = event.callback.payload
    user_id = event.callback.user.user_id

    # t:chat:write:{ticket_id} — start FSM to enter message
    if payload.startswith("t:chat:write:"):
        ticket_id = int(payload.split(":")[3])
        async with async_session_factory() as session:
            async with session.begin():
                ticket = await get_ticket(session, ticket_id)
                if ticket is None:
                    await event.answer(notification="Тикет не найден")
                    return
                user = await get_user(session, user_id)
                role = user.role if user else UserRole.student
                if role == UserRole.student and ticket.student_id != user_id:
                    await event.answer(notification="Нет доступа")
                    return
                if role == UserRole.teacher and ticket.teacher_user_id != user_id:
                    await event.answer(notification="Нет доступа")
                    return
                if ticket.status == TicketStatus.closed:
                    await event.answer(notification="Обращение закрыто")
                    return
                number = ticket.number

        await context.set_state(ChatMessage.enter_text)
        await context.update_data(ticket_id=ticket_id)
        await event.answer()
        await event.message.edit(
            text=f"Введите сообщение для обращения **{number}**:",
            attachments=[_cancel_chat_kb(ticket_id).as_markup()],
            parse_mode=MD,
        )
        return

    # t:chat:more:{ticket_id}:{before_id} — paginate older messages
    if payload.startswith("t:chat:more:"):
        parts = payload.split(":")
        ticket_id, before_id = int(parts[3]), int(parts[4])
    else:
        # t:chat:{ticket_id} — initial / refresh
        ticket_id = int(payload.split(":")[2])
        before_id = None

    result = await _chat_screen(ticket_id, user_id, before_id)
    if result is None:
        await event.answer(notification="Тикет не найден или нет доступа")
        return
    await event.answer()
    await event.message.edit(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)


@router.message_created(ChatMessage.enter_text, F.message.body.text)
async def on_chat_text(event: MessageCreated, context: BaseContext) -> None:
    data = await context.get_data()
    ticket_id = int(data.get("ticket_id", 0))
    user_id = event.message.sender.user_id
    text = event.message.body.text.strip()

    if not text:
        await event.message.answer("Текст не может быть пустым. Попробуйте ещё раз.")
        return

    async with async_session_factory() as session:
        async with session.begin():
            user = await get_user(session, user_id)
            role = user.role if user else UserRole.student
            ticket = await get_ticket(session, ticket_id)
            if ticket is None:
                await context.clear()
                await event.message.answer("Тикет не найден.")
                return
            if role == UserRole.student and ticket.student_id != user_id:
                await context.clear()
                await event.message.answer("Нет доступа.")
                return
            if role == UserRole.teacher and ticket.teacher_user_id != user_id:
                await context.clear()
                await event.message.answer("Нет доступа.")
                return

            try:
                await send_message(
                    session,
                    ticket=ticket,
                    sender_user_id=user_id,
                    sender_role=role.value,
                    text=text,
                )
            except ChatError as exc:
                await event.message.answer(exc.message)
                return

            sender_name = (user.full_name or user.display_name) if user else str(user_id)
            await notify_new_chat_message(session, ticket, sender_name, role.value, text)

    await context.clear()
    result = await _chat_screen(ticket_id, user_id)
    if result:
        await event.message.answer(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)
    else:
        await event.message.answer("Сообщение отправлено.")


@router.message_callback(F.callback.payload.startswith("fsm:cancel:chat:"))
async def on_fsm_cancel_chat(event: MessageCallback, context: BaseContext) -> None:
    ticket_id = int(event.callback.payload.split(":")[3])
    await context.clear()
    await event.answer(notification="Отменено")
    result = await _chat_screen(ticket_id, event.callback.user.user_id)
    if result:
        await event.message.edit(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)


dp.include_routers(router)
