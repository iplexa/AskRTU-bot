"""Handoff endpoint: mini-app → bot chat with context preservation.

POST /api/handoff/to-chat  {context: "ticket:123" | "list:teacher:queue:0" | "menu"}

Validates initData, checks permissions, sends (or edits) the user's active
chat message with the requested screen, returns {ok: true}.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import CurrentUser, current_user, get_session
from bot.instance import bot
from bot.keyboards import build_card_kb, build_list_kb, main_menu_kb
from db.models import TicketHistory, TicketStatus, UserRole
from db.repo import (
    get_active_message,
    get_student_tickets,
    get_teacher_tickets_by_status,
    get_ticket,
    set_active_message,
)
from maxapi.enums.parse_mode import ParseMode
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from presentation.context import decode_context
from presentation.screens import page_slice, ticket_card_text

log = logging.getLogger(__name__)
router = APIRouter()
MD = ParseMode.MARKDOWN

MENU_TEXT = "Главное меню. Выберите действие:"


class HandoffRequest(BaseModel):
    context: str


async def _load_history(session: AsyncSession, ticket_id: int) -> list[TicketHistory]:
    result = await session.execute(
        select(TicketHistory)
        .where(TicketHistory.ticket_id == ticket_id)
        .order_by(TicketHistory.ts)
    )
    return list(result.scalars().all())


async def _build_screen(
    ctx: dict,
    cu: CurrentUser,
    session: AsyncSession,
) -> tuple[str, InlineKeyboardBuilder]:
    screen = ctx["screen"]
    role = cu.role
    user_id = cu.user_id

    if screen == "ticket":
        ticket_id = ctx["id"]
        ticket = await get_ticket(session, ticket_id)
        if ticket is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ticket not found")
        if role == UserRole.student and ticket.student_id != user_id:
            raise HTTPException(status.HTTP_403_FORBIDDEN)
        if role == UserRole.teacher and ticket.teacher_user_id != user_id:
            raise HTTPException(status.HTTP_403_FORBIDDEN)
        history = await _load_history(session, ticket_id)
        return ticket_card_text(ticket, history), build_card_kb(ticket, role)

    if screen == "list":
        tab = ctx.get("tab", "mine")
        page = ctx.get("page", 0)

        if tab == "mine":
            tickets = await get_student_tickets(session, user_id) if role == UserRole.student else []
        elif tab == "queue":
            tickets = await get_teacher_tickets_by_status(session, user_id, [TicketStatus.new]) if role == UserRole.teacher else []
        elif tab == "active":
            if role == UserRole.teacher:
                statuses = [TicketStatus.in_progress, TicketStatus.awaiting_clarification, TicketStatus.assigned]
                tickets = await get_teacher_tickets_by_status(session, user_id, statuses)
            else:
                tickets = []
        elif tab == "closed":
            tickets = await get_teacher_tickets_by_status(session, user_id, [TicketStatus.closed]) if role == UserRole.teacher else []
        else:
            tickets = []

        items_page, page, total_pages = page_slice(tickets, page)
        _labels = {"mine": "Мои обращения", "queue": "Очередь", "active": "Активные", "closed": "Закрытые"}
        label = _labels.get(tab, "Тикеты")
        count = f"{len(tickets)} тикет(ов)" if tickets else "список пуст"
        text = f"**{label}** — {count}"
        return text, build_list_kb(items_page, page, total_pages, tab, role)

    # menu (default)
    return MENU_TEXT, main_menu_kb(role=role, is_admin=(role == UserRole.admin))


async def _try_edit(message_id: int, user_id: int, text: str, kb: InlineKeyboardBuilder) -> bool:
    """Try to edit an existing message. Returns True on success."""
    try:
        await bot.edit_message(
            message_id=message_id,
            user_id=user_id,
            text=text,
            attachments=[kb.as_markup()],
            parse_mode=MD,
        )
        return True
    except Exception:
        return False


@router.post("/api/handoff/to-chat")
async def handoff_to_chat(
    body: HandoffRequest,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    ctx = decode_context(body.context)
    user_id = cu.user_id

    text, kb = await _build_screen(ctx, cu, session)

    # Try to reuse the last active message (edit it in-place)
    active = await get_active_message(session, user_id)
    sent_id: int | None = None

    if active:
        if await _try_edit(active.message_id, user_id, text, kb):
            sent_id = active.message_id

    if sent_id is None:
        try:
            msg = await bot.send_message(
                user_id=user_id,
                text=text,
                attachments=[kb.as_markup()],
                parse_mode=MD,
            )
            # maxapi send_message returns the sent message object
            sent_id = getattr(msg, "message_id", None) or getattr(msg, "id", None)
        except Exception as exc:
            log.warning("Handoff send failed for user %s: %s", user_id, exc)
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Cannot deliver message — start the bot first (/start)",
            )

    if sent_id:
        await set_active_message(session, user_id, int(sent_id))

    return {"ok": True}
