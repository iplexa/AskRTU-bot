"""Chat service — message creation, retrieval and read tracking."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Ticket, TicketMessage, TicketMessageRead, TicketStatus

MAX_MESSAGE_LEN = 2000
_RATE_WINDOW_SECS = 60
_RATE_LIMIT = 10  # messages per window per user per ticket


class ChatError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


async def get_messages(
    session: AsyncSession,
    ticket_id: int,
    limit: int = 50,
    before_id: int | None = None,
    since_id: int | None = None,
) -> list[TicketMessage]:
    query = select(TicketMessage).where(
        TicketMessage.ticket_id == ticket_id,
        TicketMessage.deleted_at.is_(None),
    )
    if before_id is not None:
        query = query.where(TicketMessage.id < before_id)
    if since_id is not None:
        query = query.where(TicketMessage.id > since_id)
    query = query.order_by(TicketMessage.id.desc()).limit(min(limit, 101))
    result = await session.execute(query)
    msgs = list(result.scalars().all())
    return list(reversed(msgs))


async def send_message(
    session: AsyncSession,
    ticket: Ticket,
    sender_user_id: int,
    sender_role: str,
    text: str,
    client_message_id: str | None = None,
) -> TicketMessage:
    if ticket.status == TicketStatus.closed:
        raise ChatError("Обращение закрыто, отправка сообщений недоступна", 409)

    text = text.strip()
    if not text:
        raise ChatError("Текст сообщения не может быть пустым", 422)
    if len(text) > MAX_MESSAGE_LEN:
        raise ChatError(f"Сообщение слишком длинное (максимум {MAX_MESSAGE_LEN} символов)", 422)

    # Idempotency: return existing message if same client_message_id from same sender
    if client_message_id:
        existing_q = await session.execute(
            select(TicketMessage).where(
                TicketMessage.ticket_id == ticket.id,
                TicketMessage.sender_user_id == sender_user_id,
                TicketMessage.client_message_id == client_message_id,
            )
        )
        existing = existing_q.scalar_one_or_none()
        if existing is not None:
            return existing

    # Rate limit
    cutoff = datetime.utcnow() - timedelta(seconds=_RATE_WINDOW_SECS)
    count_q = await session.execute(
        select(func.count()).select_from(TicketMessage).where(
            TicketMessage.ticket_id == ticket.id,
            TicketMessage.sender_user_id == sender_user_id,
            TicketMessage.created_at > cutoff,
            TicketMessage.is_system == False,  # noqa: E712
        )
    )
    if (count_q.scalar() or 0) >= _RATE_LIMIT:
        raise ChatError("Слишком много сообщений. Подождите немного.", 429)

    msg = TicketMessage(
        ticket_id=ticket.id,
        sender_user_id=sender_user_id,
        sender_role=sender_role,
        text=text,
        client_message_id=client_message_id,
    )
    session.add(msg)
    await session.flush()
    return msg


async def mark_read(
    session: AsyncSession,
    user_id: int,
    ticket_id: int,
    last_message_id: int,
) -> None:
    result = await session.execute(
        select(TicketMessageRead).where(
            TicketMessageRead.user_id == user_id,
            TicketMessageRead.ticket_id == ticket_id,
        )
    )
    read = result.scalar_one_or_none()
    if read is None:
        session.add(TicketMessageRead(
            user_id=user_id,
            ticket_id=ticket_id,
            last_read_message_id=last_message_id,
        ))
    elif read.last_read_message_id is None or last_message_id > read.last_read_message_id:
        read.last_read_message_id = last_message_id
        read.updated_at = datetime.utcnow()
    await session.flush()


async def get_unread_counts(
    session: AsyncSession,
    user_id: int,
    ticket_ids: list[int],
) -> dict[int, int]:
    """Returns {ticket_id: unread_count}. Two DB queries regardless of list size."""
    if not ticket_ids:
        return {}

    reads_q = await session.execute(
        select(TicketMessageRead.ticket_id, TicketMessageRead.last_read_message_id).where(
            TicketMessageRead.user_id == user_id,
            TicketMessageRead.ticket_id.in_(ticket_ids),
        )
    )
    reads: dict[int, int | None] = {row.ticket_id: row.last_read_message_id for row in reads_q}

    msgs_q = await session.execute(
        select(TicketMessage.ticket_id, TicketMessage.id).where(
            TicketMessage.ticket_id.in_(ticket_ids),
            TicketMessage.sender_user_id != user_id,
            TicketMessage.deleted_at.is_(None),
        )
    )
    counts: dict[int, int] = {tid: 0 for tid in ticket_ids}
    for row in msgs_q:
        last_read = reads.get(row.ticket_id)
        if last_read is None or row.id > last_read:
            counts[row.ticket_id] += 1

    return counts
