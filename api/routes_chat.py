"""Chat API: GET/POST /api/tickets/{id}/messages."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from api.chat_service import ChatError, get_messages, mark_read, send_message
from api.deps import CurrentUser, current_user, get_session
from db.models import TicketMessage, UserRole
from db.repo import get_ticket

router = APIRouter()


class MessageOut(BaseModel):
    id: int
    sender_user_id: int
    sender_role: str
    text: str
    created_at: str
    is_system: bool


class MessagesResponse(BaseModel):
    messages: list[MessageOut]
    has_more: bool


class MessageCreate(BaseModel):
    text: str
    client_message_id: str | None = None


def _out(msg: TicketMessage) -> MessageOut:
    return MessageOut(
        id=msg.id,
        sender_user_id=msg.sender_user_id,
        sender_role=msg.sender_role,
        text=msg.text,
        created_at=msg.created_at.isoformat(),
        is_system=msg.is_system,
    )


async def _check_access(session, ticket_id: int, cu: CurrentUser):
    ticket = await get_ticket(session, ticket_id)
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    if cu.role == UserRole.student and ticket.student_id != cu.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Forbidden")
    if cu.role == UserRole.teacher and ticket.teacher_user_id != cu.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Forbidden")
    if cu.role == UserRole.moderator:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return ticket


@router.get("/api/tickets/{ticket_id}/messages", response_model=MessagesResponse)
async def get_ticket_messages(
    ticket_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    before_id: int | None = Query(default=None),
    since_id: int | None = Query(default=None),
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    await _check_access(session, ticket_id, cu)
    msgs = await get_messages(session, ticket_id, limit=limit + 1, before_id=before_id, since_id=since_id)
    has_more = len(msgs) > limit
    if has_more:
        msgs = msgs[1:]  # drop oldest extra, keeping the `limit` newest

    # Mark last message as read (not for polling calls that use since_id)
    if msgs and since_id is None:
        await mark_read(session, cu.user_id, ticket_id, msgs[-1].id)

    return MessagesResponse(messages=[_out(m) for m in msgs], has_more=has_more)


@router.post("/api/tickets/{ticket_id}/messages", response_model=MessageOut, status_code=201)
async def post_ticket_message(
    ticket_id: int,
    body: MessageCreate,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    ticket = await _check_access(session, ticket_id, cu)
    try:
        msg = await send_message(
            session,
            ticket=ticket,
            sender_user_id=cu.user_id,
            sender_role=cu.role.value,
            text=body.text,
            client_message_id=body.client_message_id,
        )
    except ChatError as exc:
        raise HTTPException(exc.status_code, detail=exc.message)

    # Notify the other party asynchronously (best-effort)
    sender_name = (cu.user.full_name or cu.user.display_name) if cu.user else str(cu.user_id)
    from bot.notify import notify_new_chat_message
    await notify_new_chat_message(session, ticket, sender_name, cu.role.value, body.text)

    return _out(msg)
