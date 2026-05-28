"""Ticket screens in chat — list, card, teacher actions, create wizard."""
from __future__ import annotations

import uuid
import logging
import json

from maxapi import F
from maxapi.context.base import BaseContext
from maxapi.dispatcher import Router
from maxapi.enums.parse_mode import ParseMode
from maxapi.types.attachments.buttons.callback_button import CallbackButton
from maxapi.types.updates.message_callback import MessageCallback
from maxapi.types.updates.message_created import MessageCreated
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from api.ticket_service import (
    CLARIFICATION_TYPES,
    TicketActionError,
    accept_ticket_action,
    account_delete_preview,
    answer_clarification_action,
    answer_ticket_action,
    choose_consultation_slot_action,
    close_consultation_due_action,
    close_ticket_action,
    delete_account_action,
    offer_consultation_action,
    rate_ticket_action,
    reassign_ticket_action,
    request_clarification_action,
)
from api.scheduler import schedule_consultation_close
from bot.instance import dp
from bot.keyboards import build_card_kb, build_list_kb
from bot.notify import notify_teacher
from bot.states import (
    ConsultationOffer,
    CreateTicket,
    ModeratorReassign,
    StudentClarificationAnswer,
    TeacherAnswer,
    TeacherClarify,
    TeacherClose,
)
from config import TEACHERS
from db.engine import async_session_factory
from db.models import Consultation, Rating, Ticket, TicketHistory, TicketOutcome, TicketStatus, UserRole
from db.repo import (
    add_history,
    create_ticket,
    get_all_teacher_stubs,
    get_student_tickets,
    get_teacher_tickets_by_status,
    get_ticket,
    get_ticket_by_dedup_key,
    get_user,
)
from presentation.screens import page_slice, teacher_name

log = logging.getLogger(__name__)
router = Router()
MD = ParseMode.MARKDOWN

CATEGORIES = [
    "Лабораторные работы",
    "Проект",
    "Доступы",
    "Оценивание",
    "Пересдача",
    "Прочее",
]

OUTCOME_TEXT = {
    TicketOutcome.resolved.value: "Решено",
    TicketOutcome.redirected.value: "Перенаправлено",
    TicketOutcome.rejected.value: "Отказано с причиной",
    TicketOutcome.consultation_scheduled.value: "Консультация назначена",
}


# ── DB helpers ────────────────────────────────────────────────────────────────

async def _load_history(session, ticket_id: int) -> list[TicketHistory]:
    result = await session.execute(
        select(TicketHistory)
        .where(TicketHistory.ticket_id == ticket_id)
        .order_by(TicketHistory.ts)
    )
    return list(result.scalars().all())


async def _load_consultation(session, ticket_id: int) -> Consultation | None:
    result = await session.execute(select(Consultation).where(Consultation.ticket_id == ticket_id))
    return result.scalar_one_or_none()


async def _fetch_card(ticket_id: int, user_id: int) -> tuple[str, InlineKeyboardBuilder] | None:
    """Single session: get user role + ticket + history, check access, return (text, kb)."""
    from presentation.screens import ticket_card_text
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
            history = await _load_history(session, ticket_id)
            rating = await session.get(Rating, ticket_id)

    text = ticket_card_text(ticket, history)
    kb = build_card_kb(ticket, role, rating=rating.value if rating else None)
    return text, kb


# ── Wizard keyboards (local — not shared outside this module) ─────────────────

async def _teachers_kb(page: int = 0) -> InlineKeyboardBuilder:
    async with async_session_factory() as session:
        async with session.begin():
            all_teachers = await get_all_teacher_stubs(session)
    items, page, total_pages = page_slice(all_teachers, page)
    kb = InlineKeyboardBuilder()
    for t in items:
        kb.row(CallbackButton(text=t.name, payload=f"t:ct:teacher:{t.dir_id}"))
    nav = []
    if page > 0:
        nav.append(CallbackButton(text="◀", payload=f"t:ct:tpage:{page - 1}"))
    if total_pages > 1:
        nav.append(CallbackButton(text=f"{page + 1}/{total_pages}", payload="nav:noop"))
    if page < total_pages - 1:
        nav.append(CallbackButton(text="▶", payload=f"t:ct:tpage:{page + 1}"))
    if nav:
        kb.row(*nav)
    kb.row(CallbackButton(text="✕ Отмена", payload="t:ct:cancel"))
    return kb


def _categories_kb() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    for cat in CATEGORIES:
        kb.row(CallbackButton(text=cat, payload=f"t:ct:cat:{cat}"))
    kb.row(CallbackButton(text="✕ Отмена", payload="t:ct:cancel"))
    return kb


def _clarify_kb(ticket_id: int, selected: list[str], has_comment: bool) -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    selected_set = set(selected)
    for type_id, label in CLARIFICATION_TYPES.items():
        prefix = "✓ " if type_id in selected_set else ""
        kb.row(CallbackButton(text=f"{prefix}{label}", payload=f"t:clarify:toggle:{type_id}"))
    kb.row(
        CallbackButton(text="Без комментария", payload="t:clarify:nocomment"),
        CallbackButton(text="Добавить комментарий" if not has_comment else "Изменить комментарий", payload="t:clarify:comment"),
    )
    kb.row(CallbackButton(text="Отправить", payload=f"t:clarify:send:{ticket_id}"))
    kb.row(CallbackButton(text="← Назад", payload=f"t:open:{ticket_id}"), CallbackButton(text="🏠 Меню", payload="menu:home"))
    return kb


def _clarify_text(number: str, selected: list[str], comment: str | None) -> str:
    chosen = ", ".join(CLARIFICATION_TYPES[t] for t in selected) if selected else "не выбрано"
    comment_text = comment if comment else "без комментария"
    return (
        f"**Уточнение по тикету {number}**\n\n"
        f"Выберите один или несколько пунктов.\n\n"
        f"Типы: {chosen}\n"
        f"Комментарий: {comment_text}"
    )


def _close_kb(ticket_id: int) -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    for outcome, label in OUTCOME_TEXT.items():
        kb.row(CallbackButton(text=label, payload=f"t:closepick:{ticket_id}:{outcome}"))
    kb.row(CallbackButton(text="← Назад", payload=f"t:open:{ticket_id}"), CallbackButton(text="🏠 Меню", payload="menu:home"))
    return kb


def _consultation_offer_kb(ticket_id: int, slots: list[str]) -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="Добавить ещё", payload="t:co:add"))
    if slots:
        kb.row(CallbackButton(text="Готово", payload=f"t:co:done:{ticket_id}"))
    kb.row(CallbackButton(text="← Назад", payload=f"t:open:{ticket_id}"), CallbackButton(text="🏠 Меню", payload="menu:home"))
    return kb


def _consultation_choose_kb(ticket_id: int, slots: list[str]) -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    for i, slot in enumerate(slots):
        kb.row(CallbackButton(text=slot, payload=f"t:cchoose:{ticket_id}:{i}"))
    kb.row(CallbackButton(text="← Назад", payload=f"t:open:{ticket_id}"), CallbackButton(text="🏠 Меню", payload="menu:home"))
    return kb


def _cancel_ticket_kb(ticket_id: int) -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="✕ Отменить", payload=f"fsm:cancel:tc:{ticket_id}"))
    return kb


def _cancel_clarify_cmt_kb() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="✕ Отменить", payload="fsm:cancel:clarify_cmt"))
    return kb


def _cancel_create_kb() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="✕ Отменить", payload="t:ct:cancel"))
    return kb


def _delete_preview_kb() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="Подтверждаю удаление", payload="account:delete:confirm"))
    kb.row(CallbackButton(text="Отмена", payload="menu:home"))
    return kb


def _moderation_list_kb(tickets: list[Ticket], page: int, total_pages: int) -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    for ticket in tickets:
        kb.row(CallbackButton(
            text=f"{ticket.number} · {ticket.category} · {teacher_name(ticket.teacher_dir_id)}",
            payload=f"m:open:{ticket.id}",
        ))
    nav = []
    if page > 0:
        nav.append(CallbackButton(text="◀", payload=f"m:list:{page - 1}"))
    if total_pages > 1:
        nav.append(CallbackButton(text=f"{page + 1}/{total_pages}", payload="nav:noop"))
    if page < total_pages - 1:
        nav.append(CallbackButton(text="▶", payload=f"m:list:{page + 1}"))
    if nav:
        kb.row(*nav)
    kb.row(CallbackButton(text="🏠 Меню", payload="menu:home"))
    return kb


def _moderation_teacher_kb(ticket_id: int) -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    for teacher in TEACHERS:
        kb.row(CallbackButton(text=teacher.name, payload=f"m:teacher:{ticket_id}:{teacher.dir_id}"))
    kb.row(CallbackButton(text="← Назад", payload=f"m:open:{ticket_id}"), CallbackButton(text="🏠 Меню", payload="menu:home"))
    return kb


# ── List screens ──────────────────────────────────────────────────────────────

@router.message_callback(F.callback.payload.startswith("t:list:"))
async def on_ticket_list(event: MessageCallback, context: BaseContext) -> None:
    parts = event.callback.payload.split(":")
    list_type = parts[2] if len(parts) > 2 else "mine"
    page = int(parts[3]) if len(parts) > 3 else 0
    user_id = event.callback.user.user_id

    async with async_session_factory() as session:
        async with session.begin():
            user = await get_user(session, user_id)
            role = user.role if user else UserRole.student

            if list_type == "mine" and role == UserRole.student:
                tickets = await get_student_tickets(session, user_id)
            elif list_type == "queue" and role == UserRole.teacher:
                tickets = await get_teacher_tickets_by_status(session, user_id, [TicketStatus.new])
            elif list_type == "active" and role == UserRole.teacher:
                statuses = [TicketStatus.in_progress, TicketStatus.awaiting_clarification, TicketStatus.assigned]
                tickets = await get_teacher_tickets_by_status(session, user_id, statuses)
            elif list_type == "closed" and role == UserRole.teacher:
                tickets = await get_teacher_tickets_by_status(session, user_id, [TicketStatus.closed])
            else:
                tickets = []

    items_page, page, total_pages = page_slice(tickets, page)
    _labels = {"mine": "Мои обращения", "queue": "Очередь", "active": "Активные", "closed": "Закрытые"}
    label = _labels.get(list_type, "Тикеты")
    count = f"{len(tickets)} тикет(ов)" if tickets else "список пуст"
    text = f"**{label}** — {count}"

    kb = build_list_kb(items_page, page, total_pages, list_type, role)
    await event.answer()
    await event.message.edit(text=text, attachments=[kb.as_markup()], parse_mode=MD)


# ── Ticket card ───────────────────────────────────────────────────────────────

@router.message_callback(F.callback.payload.startswith("t:open:"))
async def on_ticket_open(event: MessageCallback, context: BaseContext) -> None:
    ticket_id = int(event.callback.payload.split(":")[2])
    result = await _fetch_card(ticket_id, event.callback.user.user_id)
    if result is None:
        await event.answer(notification="Тикет не найден или нет доступа")
        return
    await event.answer()
    await event.message.edit(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)


# ── Teacher: accept ───────────────────────────────────────────────────────────

@router.message_callback(F.callback.payload.startswith("t:accept:"))
async def on_ticket_accept(event: MessageCallback, context: BaseContext) -> None:
    ticket_id = int(event.callback.payload.split(":")[2])
    user_id = event.callback.user.user_id
    notif = ""

    async with async_session_factory() as session:
        async with session.begin():
            try:
                await accept_ticket_action(session, ticket_id, user_id)
                notif = "Принято в работу"
            except TicketActionError as exc:
                if exc.status_code == 403:
                    await event.answer(notification="Нет доступа")
                    return
                notif = "Уже обработан" if exc.status_code == 409 else exc.message

    await event.answer(notification=notif)
    result = await _fetch_card(ticket_id, user_id)
    if result:
        await event.message.edit(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)


# ── Teacher: close with outcome ───────────────────────────────────────────────

@router.message_callback(F.callback.payload.startswith("t:close:"))
async def on_ticket_close(event: MessageCallback, context: BaseContext) -> None:
    ticket_id = int(event.callback.payload.split(":")[2])
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            ticket = await get_ticket(session, ticket_id)
            if ticket is None or ticket.teacher_user_id != user_id:
                await event.answer(notification="Нет доступа")
                return
            if ticket.status == TicketStatus.closed:
                await event.answer(notification="Уже закрыт")
                return
            number = ticket.number

    await context.set_state(TeacherClose.choose_outcome)
    await context.update_data(ticket_id=ticket_id)
    await event.answer()
    await event.message.edit(
        text=f"**Закрытие тикета {number}**\n\nВыберите итог:",
        attachments=[_close_kb(ticket_id).as_markup()],
        parse_mode=MD,
    )


@router.message_callback(F.callback.payload.startswith("t:closepick:"))
async def on_ticket_close_outcome(event: MessageCallback, context: BaseContext) -> None:
    _, _, ticket_id_raw, outcome_raw = event.callback.payload.split(":", 3)
    ticket_id = int(ticket_id_raw)
    user_id = event.callback.user.user_id
    try:
        outcome = TicketOutcome(outcome_raw)
    except ValueError:
        await event.answer(notification="Неизвестный итог")
        return

    if outcome == TicketOutcome.rejected:
        await context.set_state(TeacherClose.enter_reject_reason)
        await context.update_data(ticket_id=ticket_id, outcome=outcome.value)
        await event.answer()
        await event.message.edit(
            text="Укажите причину отказа одной строкой:",
            attachments=[_cancel_ticket_kb(ticket_id).as_markup()],
            parse_mode=MD,
        )
        return

    async with async_session_factory() as session:
        async with session.begin():
            try:
                await close_ticket_action(session, ticket_id, user_id, outcome)
                notif = "Тикет закрыт"
            except TicketActionError as exc:
                notif = "Уже закрыт" if exc.status_code == 409 else exc.message

    await context.clear()
    await event.answer(notification=notif)
    result = await _fetch_card(ticket_id, user_id)
    if result:
        await event.message.edit(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)


@router.message_created(TeacherClose.enter_reject_reason, F.message.body.text)
async def on_ticket_close_reject_reason(event: MessageCreated, context: BaseContext) -> None:
    data = await context.get_data()
    ticket_id = int(data.get("ticket_id"))
    user_id = event.message.sender.user_id
    reason = event.message.body.text.strip()

    if not reason:
        await event.message.answer("Причина обязательна. Попробуйте ещё раз.")
        return

    async with async_session_factory() as session:
        async with session.begin():
            try:
                await close_ticket_action(session, ticket_id, user_id, TicketOutcome.rejected, reason)
                text = "Тикет закрыт."
            except TicketActionError as exc:
                text = exc.message

    await context.clear()
    result = await _fetch_card(ticket_id, user_id)
    if result:
        await event.message.answer(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)
    else:
        await event.message.answer(text, parse_mode=MD)


# ── Teacher: answer (FSM) ─────────────────────────────────────────────────────

@router.message_callback(F.callback.payload.startswith("t:answer:"))
async def on_ticket_answer_start(event: MessageCallback, context: BaseContext) -> None:
    ticket_id = int(event.callback.payload.split(":")[2])
    user_id = event.callback.user.user_id

    async with async_session_factory() as session:
        async with session.begin():
            ticket = await get_ticket(session, ticket_id)
            if ticket is None or ticket.teacher_user_id != user_id:
                await event.answer(notification="Нет доступа")
                return
            if ticket.status == TicketStatus.closed:
                await event.answer(notification="Тикет закрыт")
                return
            number = ticket.number

    await context.set_state(TeacherAnswer.enter_text)
    await context.update_data(ticket_id=ticket_id)
    await event.answer()
    await event.message.edit(
        text=f"Введите ответ по тикету **{number}**:",
        attachments=[_cancel_ticket_kb(ticket_id).as_markup()],
        parse_mode=MD,
    )


@router.message_created(TeacherAnswer.enter_text, F.message.body.text)
async def on_teacher_answer_text(event: MessageCreated, context: BaseContext) -> None:
    data = await context.get_data()
    ticket_id = data.get("ticket_id")
    user_id = event.message.sender.user_id
    answer_text = event.message.body.text.strip()

    if not answer_text:
        await event.message.answer("Текст ответа не может быть пустым. Попробуйте ещё раз.")
        return

    async with async_session_factory() as session:
        async with session.begin():
            try:
                ticket = await answer_ticket_action(session, ticket_id, user_id, answer_text)
            except TicketActionError as exc:
                if exc.status_code == 403:
                    await event.message.answer("Нет доступа.")
                    await context.clear()
                    return
                if exc.status_code == 409:
                    await event.message.answer("Тикет уже закрыт.")
                    await context.clear()
                    return
                await event.message.answer(exc.message)
                return
            if ticket is None:
                await event.message.answer("Нет доступа.")
                await context.clear()
                return

    await context.clear()
    result = await _fetch_card(ticket_id, user_id)
    if result:
        await event.message.answer(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)
    else:
        await event.message.answer("Ответ сохранён.")


# ── Teacher: clarification request ───────────────────────────────────────────

@router.message_callback(F.callback.payload.startswith("t:clarify:"))
async def on_ticket_clarify(event: MessageCallback, context: BaseContext) -> None:
    payload = event.callback.payload
    user_id = event.callback.user.user_id

    if payload.startswith("t:clarify:toggle:"):
        type_id = payload.split(":")[3]
        if type_id not in CLARIFICATION_TYPES:
            await event.answer(notification="Неизвестный тип")
            return
        data = await context.get_data()
        ticket_id = int(data.get("ticket_id", 0))
        selected = list(data.get("types", []))
        if type_id in selected:
            selected.remove(type_id)
        else:
            selected.append(type_id)
        await context.update_data(types=selected)
        number = data.get("ticket_number", "")
        comment = data.get("comment")
        await event.answer()
        await event.message.edit(
            text=_clarify_text(number, selected, comment),
            attachments=[_clarify_kb(ticket_id, selected, bool(comment)).as_markup()],
            parse_mode=MD,
        )
        return

    if payload == "t:clarify:nocomment":
        data = await context.get_data()
        await context.update_data(comment=None)
        ticket_id = int(data.get("ticket_id", 0))
        selected = list(data.get("types", []))
        await event.answer()
        await event.message.edit(
            text=_clarify_text(data.get("ticket_number", ""), selected, None),
            attachments=[_clarify_kb(ticket_id, selected, False).as_markup()],
            parse_mode=MD,
        )
        return

    if payload == "t:clarify:comment":
        await context.set_state(TeacherClarify.enter_comment)
        await event.answer()
        await event.message.edit(
            text="Введите комментарий одной строкой:",
            attachments=[_cancel_clarify_cmt_kb().as_markup()],
            parse_mode=MD,
        )
        return

    if payload.startswith("t:clarify:send:"):
        data = await context.get_data()
        ticket_id = int(payload.split(":")[3])
        selected = list(data.get("types", []))
        comment = data.get("comment")
        async with async_session_factory() as session:
            async with session.begin():
                try:
                    await request_clarification_action(session, ticket_id, user_id, selected, comment)
                    notif = "Уточнение отправлено"
                except TicketActionError as exc:
                    notif = exc.message
        await context.clear()
        await event.answer(notification=notif)
        result = await _fetch_card(ticket_id, user_id)
        if result:
            await event.message.edit(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)
        return

    ticket_id = int(payload.split(":")[2])
    async with async_session_factory() as session:
        async with session.begin():
            ticket = await get_ticket(session, ticket_id)
            if ticket is None or ticket.teacher_user_id != user_id:
                await event.answer(notification="Нет доступа")
                return
            if ticket.status == TicketStatus.closed:
                await event.answer(notification="Тикет закрыт")
                return
            number = ticket.number

    await context.set_state(TeacherClarify.choose_types)
    await context.update_data(ticket_id=ticket_id, ticket_number=number, types=[], comment=None)
    await event.answer()
    await event.message.edit(
        text=_clarify_text(number, [], None),
        attachments=[_clarify_kb(ticket_id, [], False).as_markup()],
        parse_mode=MD,
    )


@router.message_created(TeacherClarify.enter_comment, F.message.body.text)
async def on_clarify_comment(event: MessageCreated, context: BaseContext) -> None:
    text = event.message.body.text.strip()
    if len(text) > 300:
        await event.message.answer("Комментарий слишком длинный. Максимум 300 символов.")
        return
    data = await context.get_data()
    ticket_id = int(data.get("ticket_id"))
    selected = list(data.get("types", []))
    await context.set_state(TeacherClarify.choose_types)
    await context.update_data(comment=text)
    await event.message.answer(
        text=_clarify_text(data.get("ticket_number", ""), selected, text),
        attachments=[_clarify_kb(ticket_id, selected, bool(text)).as_markup()],
        parse_mode=MD,
    )


# ── Student: clarification answer + rating ──────────────────────────────────

@router.message_callback(F.callback.payload.startswith("t:clarify_answer:"))
async def on_clarification_answer_start(event: MessageCallback, context: BaseContext) -> None:
    ticket_id = int(event.callback.payload.split(":")[2])
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            ticket = await get_ticket(session, ticket_id)
            if ticket is None or ticket.student_id != user_id:
                await event.answer(notification="Нет доступа")
                return
            if ticket.status != TicketStatus.awaiting_clarification:
                await event.answer(notification="Уточнение уже не требуется")
                return
            number = ticket.number

    await context.set_state(StudentClarificationAnswer.enter_text)
    await context.update_data(ticket_id=ticket_id)
    await event.answer()
    await event.message.edit(
        text=f"Введите ответ на уточнение по тикету **{number}**:",
        attachments=[_cancel_ticket_kb(ticket_id).as_markup()],
        parse_mode=MD,
    )


@router.message_created(StudentClarificationAnswer.enter_text, F.message.body.text)
async def on_clarification_answer_text(event: MessageCreated, context: BaseContext) -> None:
    data = await context.get_data()
    ticket_id = int(data.get("ticket_id"))
    user_id = event.message.sender.user_id
    text = event.message.body.text.strip()
    if not text:
        await event.message.answer("Ответ не может быть пустым. Попробуйте ещё раз.")
        return

    async with async_session_factory() as session:
        async with session.begin():
            try:
                await answer_clarification_action(session, ticket_id, user_id, text)
                msg = "Ответ на уточнение отправлен."
            except TicketActionError as exc:
                msg = exc.message

    await context.clear()
    result = await _fetch_card(ticket_id, user_id)
    if result:
        await event.message.answer(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)
    else:
        await event.message.answer(msg, parse_mode=MD)


@router.message_callback(F.callback.payload.startswith("t:rate:"))
async def on_ticket_rate(event: MessageCallback, context: BaseContext) -> None:
    parts = event.callback.payload.split(":")
    ticket_id = int(parts[2])
    value = parts[3]  # "helpful" or "not_helpful"
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            try:
                await rate_ticket_action(session, ticket_id, user_id, value, source="bot")
                notif = "Оценка сохранена"
            except TicketActionError as exc:
                notif = exc.message
    await event.answer(notification=notif)
    result = await _fetch_card(ticket_id, user_id)
    if result:
        await event.message.edit(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)


# ── Consultation offer / choose ──────────────────────────────────────────────

@router.message_callback(F.callback.payload.startswith("t:consultation_offer:"))
async def on_consultation_offer_start(event: MessageCallback, context: BaseContext) -> None:
    ticket_id = int(event.callback.payload.split(":")[2])
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            ticket = await get_ticket(session, ticket_id)
            if ticket is None or ticket.teacher_user_id != user_id:
                await event.answer(notification="Нет доступа")
                return
            if ticket.status == TicketStatus.closed:
                await event.answer(notification="Тикет закрыт")
                return
    await context.set_state(ConsultationOffer.enter_slot)
    await context.update_data(ticket_id=ticket_id, slots=[])
    await event.answer()
    await event.message.edit(
        text="Введите слот консультации в формате `YYYY-MM-DD HH:MM`:",
        attachments=[_cancel_ticket_kb(ticket_id).as_markup()],
        parse_mode=MD,
    )


@router.message_created(ConsultationOffer.enter_slot, F.message.body.text)
async def on_consultation_slot_text(event: MessageCreated, context: BaseContext) -> None:
    data = await context.get_data()
    slots = list(data.get("slots", []))
    text = event.message.body.text.strip()
    try:
        # Reuse domain validation without writing: service will validate again on save.
        normalized = text.replace(" ", "T")
        __import__("datetime").datetime.fromisoformat(normalized)
    except ValueError:
        await event.message.answer("Не удалось распознать дату. Формат: `YYYY-MM-DD HH:MM`", parse_mode=MD)
        return
    slots.append(normalized)
    await context.set_state(ConsultationOffer.confirm)
    await context.update_data(slots=slots)
    ticket_id = int(data.get("ticket_id"))
    await event.message.answer(
        text="Слоты:\n" + "\n".join(f"• {slot}" for slot in slots),
        attachments=[_consultation_offer_kb(ticket_id, slots).as_markup()],
        parse_mode=MD,
    )


@router.message_callback(F.callback.payload == "t:co:add")
async def on_consultation_add_more(event: MessageCallback, context: BaseContext) -> None:
    data = await context.get_data()
    ticket_id = int(data.get("ticket_id", 0))
    await context.set_state(ConsultationOffer.enter_slot)
    await event.answer()
    await event.message.edit(
        text="Введите следующий слот в формате `YYYY-MM-DD HH:MM`:",
        attachments=[_cancel_ticket_kb(ticket_id).as_markup()],
        parse_mode=MD,
    )


@router.message_callback(F.callback.payload.startswith("t:co:done:"))
async def on_consultation_offer_done(event: MessageCallback, context: BaseContext) -> None:
    ticket_id = int(event.callback.payload.split(":")[3])
    user_id = event.callback.user.user_id
    data = await context.get_data()
    slots = list(data.get("slots", []))
    async with async_session_factory() as session:
        async with session.begin():
            try:
                await offer_consultation_action(session, ticket_id, user_id, slots)
                notif = "Слоты отправлены"
            except TicketActionError as exc:
                notif = exc.message
    await context.clear()
    await event.answer(notification=notif)
    result = await _fetch_card(ticket_id, user_id)
    if result:
        await event.message.edit(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)


@router.message_callback(F.callback.payload.startswith("t:consultation_choose:"))
async def on_consultation_choose_screen(event: MessageCallback, context: BaseContext) -> None:
    ticket_id = int(event.callback.payload.split(":")[2])
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            ticket = await get_ticket(session, ticket_id)
            if ticket is None or ticket.student_id != user_id:
                await event.answer(notification="Нет доступа")
                return
            consultation = await _load_consultation(session, ticket_id)
            if consultation is None:
                await event.answer(notification="Слоты не найдены")
                return
            slots = json.loads(consultation.slots_json)
    await event.answer()
    await event.message.edit(
        text="**Выберите слот консультации:**",
        attachments=[_consultation_choose_kb(ticket_id, slots).as_markup()],
        parse_mode=MD,
    )


@router.message_callback(F.callback.payload.startswith("t:cchoose:"))
async def on_consultation_choose_slot(event: MessageCallback, context: BaseContext) -> None:
    _, _, ticket_id_raw, idx_raw = event.callback.payload.split(":")
    ticket_id = int(ticket_id_raw)
    idx = int(idx_raw)
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            consultation = await _load_consultation(session, ticket_id)
            if consultation is None:
                await event.answer(notification="Слоты не найдены")
                return
            slots = json.loads(consultation.slots_json)
            if idx < 0 or idx >= len(slots):
                await event.answer(notification="Слот не найден")
                return
            slot = slots[idx]
            try:
                await choose_consultation_slot_action(session, ticket_id, user_id, slot)
                notif = "Слот выбран"
            except TicketActionError as exc:
                notif = exc.message
    schedule_consultation_close(ticket_id, slot)
    await event.answer(notification=notif)
    result = await _fetch_card(ticket_id, user_id)
    if result:
        await event.message.edit(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)


@router.message_callback(F.callback.payload.startswith("t:cclose:"))
async def on_consultation_close_now(event: MessageCallback, context: BaseContext) -> None:
    ticket_id = int(event.callback.payload.split(":")[2])
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            ticket = await get_ticket(session, ticket_id)
            if ticket is None or ticket.teacher_user_id != user_id:
                await event.answer(notification="Нет доступа")
                return
            try:
                await close_consultation_due_action(session, ticket_id, user_id)
                notif = "Тикет закрыт"
            except TicketActionError as exc:
                notif = exc.message
    await event.answer(notification=notif)
    result = await _fetch_card(ticket_id, user_id)
    if result:
        await event.message.edit(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)


# ── Account deletion ─────────────────────────────────────────────────────────

@router.message_callback(F.callback.payload == "account:delete")
async def on_account_delete_preview(event: MessageCallback, context: BaseContext) -> None:
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            preview = await account_delete_preview(session, user_id)
    text = (
        "**Удаление данных**\n\n"
        "Будет удалено:\n"
        + "\n".join(f"• {item}" for item in preview["items"])
        + "\n\n"
        f"Созданных вами тикетов: {preview['student_tickets']}\n"
        f"Назначенных тикетов, где будет убрана привязка: {preview['assigned_tickets_unlinked']}\n"
        f"Согласий: {preview['consents']}\n"
        f"Отложенных уведомлений: {preview['pending_notifications']}\n\n"
        "Действие необратимо."
    )
    await event.answer()
    await event.message.edit(text=text, attachments=[_delete_preview_kb().as_markup()], parse_mode=MD)


@router.message_callback(F.callback.payload == "account:delete:confirm")
async def on_account_delete_confirm(event: MessageCallback, context: BaseContext) -> None:
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            await delete_account_action(session, user_id)
    await context.clear()
    await event.answer(notification="Данные удалены")
    await event.message.edit(text="Ваши данные удалены.", attachments=[], parse_mode=MD)


# ── Moderator reassign ───────────────────────────────────────────────────────

@router.message_callback(F.callback.payload.startswith("m:list:"))
async def on_moderation_list(event: MessageCallback, context: BaseContext) -> None:
    page = int(event.callback.payload.split(":")[2])
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            user = await get_user(session, user_id)
            if user is None or user.role != UserRole.moderator:
                await event.answer(notification="Нет доступа")
                return
            result = await session.execute(
                select(Ticket).where(Ticket.status != TicketStatus.closed).order_by(Ticket.created_at)
            )
            tickets = list(result.scalars().all())
    items, page, total_pages = page_slice(tickets, page)
    await event.answer()
    await event.message.edit(
        text=f"**Переназначение** — {len(tickets)} тикет(ов)",
        attachments=[_moderation_list_kb(items, page, total_pages).as_markup()],
        parse_mode=MD,
    )


@router.message_callback(F.callback.payload.startswith("m:open:"))
async def on_moderation_open(event: MessageCallback, context: BaseContext) -> None:
    ticket_id = int(event.callback.payload.split(":")[2])
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            user = await get_user(session, user_id)
            if user is None or user.role != UserRole.moderator:
                await event.answer(notification="Нет доступа")
                return
            ticket = await get_ticket(session, ticket_id)
            if ticket is None:
                await event.answer(notification="Тикет не найден")
                return
    text = (
        f"**{ticket.number}**\n"
        f"Категория: {ticket.category}\n"
        f"Статус: {ticket.status.value}\n"
        f"Текущий преподаватель: {teacher_name(ticket.teacher_dir_id)}\n\n"
        "Выберите нового преподавателя:"
    )
    await event.answer()
    await event.message.edit(text=text, attachments=[_moderation_teacher_kb(ticket_id).as_markup()], parse_mode=MD)


@router.message_callback(F.callback.payload.startswith("m:teacher:"))
async def on_moderation_teacher(event: MessageCallback, context: BaseContext) -> None:
    _, _, ticket_id_raw, teacher_dir_id = event.callback.payload.split(":", 3)
    ticket_id = int(ticket_id_raw)
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            user = await get_user(session, user_id)
            if user is None or user.role != UserRole.moderator:
                await event.answer(notification="Нет доступа")
                return
    teacher = next((t for t in TEACHERS if t.dir_id == teacher_dir_id), None)
    if teacher is None:
        await event.answer(notification="Преподаватель не найден")
        return
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="Подтвердить", payload=f"m:confirm:{ticket_id}:{teacher_dir_id}"))
    kb.row(CallbackButton(text="Отмена", payload=f"m:open:{ticket_id}"))
    await event.answer()
    await event.message.edit(
        text=f"Переназначить тикет на **{teacher.name}**?",
        attachments=[kb.as_markup()],
        parse_mode=MD,
    )


@router.message_callback(F.callback.payload.startswith("m:confirm:"))
async def on_moderation_confirm(event: MessageCallback, context: BaseContext) -> None:
    _, _, ticket_id_raw, teacher_dir_id = event.callback.payload.split(":", 3)
    ticket_id = int(ticket_id_raw)
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            user = await get_user(session, user_id)
            if user is None or user.role != UserRole.moderator:
                await event.answer(notification="Нет доступа")
                return
            try:
                await reassign_ticket_action(session, ticket_id, user_id, teacher_dir_id)
                notif = "Переназначено"
            except TicketActionError as exc:
                notif = exc.message
    await event.answer(notification=notif)
    await event.message.edit(
        text="Тикет переназначен.",
        attachments=[_moderation_list_kb([], 0, 1).as_markup()],
        parse_mode=MD,
    )


# ── Create wizard ─────────────────────────────────────────────────────────────

@router.message_callback(F.callback.payload == "t:create")
async def on_ticket_create(event: MessageCallback, context: BaseContext) -> None:
    user_id = event.callback.user.user_id
    async with async_session_factory() as session:
        async with session.begin():
            user = await get_user(session, user_id)
            role = user.role if user else UserRole.student
    if role != UserRole.student:
        await event.answer(notification="Только для студентов")
        return
    await context.clear()
    await context.set_state(CreateTicket.choose_teacher)
    await event.answer()
    await event.message.edit(
        text="**Создание обращения**\n\nШаг 1/3: Выберите преподавателя:",
        attachments=[(await _teachers_kb()).as_markup()],
        parse_mode=MD,
    )


@router.message_callback(F.callback.payload.startswith("t:ct:tpage:"))
async def on_create_teacher_page(event: MessageCallback, context: BaseContext) -> None:
    page = int(event.callback.payload.split(":")[3])
    await event.answer()
    await event.message.edit(
        text="**Создание обращения**\n\nШаг 1/3: Выберите преподавателя:",
        attachments=[(await _teachers_kb(page)).as_markup()],
        parse_mode=MD,
    )


@router.message_callback(F.callback.payload.startswith("t:ct:teacher:"))
async def on_create_choose_teacher(event: MessageCallback, context: BaseContext) -> None:
    dir_id = event.callback.payload[len("t:ct:teacher:"):]
    async with async_session_factory() as session:
        async with session.begin():
            all_teachers = await get_all_teacher_stubs(session)
    teacher = next((t for t in all_teachers if t.dir_id == dir_id), None)
    if teacher is None:
        await event.answer(notification="Преподаватель не найден")
        return
    await context.update_data(teacher_dir_id=dir_id)
    await context.set_state(CreateTicket.choose_category)
    await event.answer()
    await event.message.edit(
        text=f"**Создание обращения**\n\nПреподаватель: {teacher.name}\n\nШаг 2/3: Выберите категорию:",
        attachments=[_categories_kb().as_markup()],
        parse_mode=MD,
    )


@router.message_callback(F.callback.payload.startswith("t:ct:cat:"))
async def on_create_choose_category(event: MessageCallback, context: BaseContext) -> None:
    category = event.callback.payload[len("t:ct:cat:"):]
    if category not in CATEGORIES:
        await event.answer(notification="Неизвестная категория")
        return
    data = await context.get_data()
    await context.update_data(category=category)
    await context.set_state(CreateTicket.enter_text)
    tname = teacher_name(data.get("teacher_dir_id", ""))
    await event.answer()
    await event.message.edit(
        text=(
            f"**Создание обращения**\n\n"
            f"Преподаватель: {tname}\nКатегория: {category}\n\n"
            f"Шаг 3/3: Опишите ваш вопрос (до 2000 символов):"
        ),
        attachments=[_cancel_create_kb().as_markup()],
        parse_mode=MD,
    )


@router.message_created(CreateTicket.enter_text, F.message.body.text)
async def on_create_enter_text(event: MessageCreated, context: BaseContext) -> None:
    text = event.message.body.text.strip()
    if not text:
        await event.message.answer("Текст не может быть пустым. Попробуйте ещё раз.")
        return
    if len(text) > 2000:
        await event.message.answer(f"Слишком длинный текст ({len(text)} симв.). Максимум 2000.")
        return

    await context.update_data(text=text)
    await context.set_state(CreateTicket.confirm)

    data = await context.get_data()
    tname = teacher_name(data.get("teacher_dir_id", ""))
    category = data.get("category", "")
    preview = text[:200] + ("…" if len(text) > 200 else "")

    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="✅ Отправить", payload="t:ct:confirm"))
    kb.row(CallbackButton(text="✕ Отмена", payload="t:ct:cancel"))

    await event.message.answer(
        text=(
            f"**Подтверждение обращения**\n\n"
            f"Преподаватель: {tname}\nКатегория: {category}\n\n{preview}"
        ),
        attachments=[kb.as_markup()],
        parse_mode=MD,
    )


@router.message_callback(F.callback.payload == "t:ct:confirm")
async def on_create_confirm(event: MessageCallback, context: BaseContext) -> None:
    data = await context.get_data()
    teacher_dir_id = data.get("teacher_dir_id")
    category = data.get("category")
    text = data.get("text")
    user_id = event.callback.user.user_id

    if not all([teacher_dir_id, category, text]):
        await event.answer(notification="Сессия истекла — начните заново")
        await context.clear()
        kb = InlineKeyboardBuilder()
        kb.row(CallbackButton(text="✏️ Создать обращение", payload="t:create"))
        kb.row(CallbackButton(text="🏠 Меню", payload="menu:home"))
        await event.message.edit(text="Сессия истекла.", attachments=[kb.as_markup()], parse_mode=MD)
        return

    async with async_session_factory() as session:
        async with session.begin():
            all_teachers = await get_all_teacher_stubs(session)
    teacher = next((t for t in all_teachers if t.dir_id == teacher_dir_id), None)
    if teacher is None:
        await event.answer(notification="Преподаватель не найден")
        await context.clear()
        return

    async with async_session_factory() as session:
        async with session.begin():
            db_user = await get_user(session, user_id)
            student_name = (db_user.full_name or db_user.display_name) if db_user else str(user_id)

            dedup_key = str(uuid.uuid4())
            existing = await get_ticket_by_dedup_key(session, dedup_key)
            if existing is not None:
                await context.clear()
                await event.answer(notification="Обращение уже создано")
                return

            ticket = await create_ticket(
                session,
                student_id=user_id,
                teacher_dir_id=teacher_dir_id,
                teacher_user_id=teacher.user_id,
                category=category,
                text=text,
                dedup_key=dedup_key,
            )
            await add_history(session, ticket.id, user_id, "created", f"Категория: {category}")
            await notify_teacher(session, ticket, student_name, teacher)
            ticket_id = ticket.id
            ticket_number = ticket.number

    await context.clear()
    await event.answer(notification=f"Обращение {ticket_number} создано")
    result = await _fetch_card(ticket_id, user_id)
    if result:
        await event.message.edit(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)
    else:
        await event.message.edit(
            text=f"Обращение **{ticket_number}** создано.",
            attachments=[],
            parse_mode=MD,
        )


@router.message_callback(F.callback.payload.startswith("fsm:cancel:tc:"))
async def on_fsm_cancel_to_card(event: MessageCallback, context: BaseContext) -> None:
    ticket_id = int(event.callback.payload.split(":")[3])
    await context.clear()
    await event.answer(notification="Отменено")
    result = await _fetch_card(ticket_id, event.callback.user.user_id)
    if result:
        await event.message.edit(text=result[0], attachments=[result[1].as_markup()], parse_mode=MD)
    else:
        kb = InlineKeyboardBuilder()
        kb.row(CallbackButton(text="🏠 Меню", payload="menu:home"))
        await event.message.edit(text="Действие отменено.", attachments=[kb.as_markup()], parse_mode=MD)


@router.message_callback(F.callback.payload == "fsm:cancel:clarify_cmt")
async def on_fsm_cancel_clarify_comment(event: MessageCallback, context: BaseContext) -> None:
    data = await context.get_data()
    ticket_id = int(data.get("ticket_id", 0))
    selected = list(data.get("types", []))
    comment = data.get("comment")
    number = data.get("ticket_number", "")
    await context.set_state(TeacherClarify.choose_types)
    await event.answer()
    await event.message.edit(
        text=_clarify_text(number, selected, comment),
        attachments=[_clarify_kb(ticket_id, selected, bool(comment)).as_markup()],
        parse_mode=MD,
    )


@router.message_callback(F.callback.payload == "t:ct:cancel")
async def on_create_cancel(event: MessageCallback, context: BaseContext) -> None:
    await context.clear()
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="🏠 Меню", payload="menu:home"))
    await event.answer(notification="Отменено")
    await event.message.edit(
        text="Создание обращения отменено.",
        attachments=[kb.as_markup()],
        parse_mode=MD,
    )


# ── nav:noop ──────────────────────────────────────────────────────────────────

@router.message_callback(F.callback.payload == "nav:noop")
async def on_noop(event: MessageCallback, context: BaseContext) -> None:
    await event.answer()


dp.include_routers(router)
