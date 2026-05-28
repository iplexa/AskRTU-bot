"""Repository — функции доступа к данным. Бизнес-логика здесь не реализована."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import (
    Consent,
    Journal,
    PendingNotification,
    Ticket,
    TicketHistory,
    TicketStatus,
    User,
    UserActiveMessage,
    UserRole,
)

if TYPE_CHECKING:
    pass


async def get_or_create_user(
    session: AsyncSession,
    user_id: int,
    display_name: str,
    role: UserRole = UserRole.student,
    force_role: bool = True,
) -> User:
    """
    force_role=True  — роль из config всегда перезаписывает DB (для moderator/teacher из конфига).
    force_role=False — для новых пользователей ставим default; у существующих DB-роль не трогаем
                       (позволяет менять роль через /admin панель).
    """
    result = await session.execute(select(User).where(User.user_id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(user_id=user_id, max_id=user_id, display_name=display_name, role=role)
        session.add(user)
    else:
        user.display_name = display_name
        if user.max_id is None:
            user.max_id = user_id
        if force_role:
            user.role = role
    await session.flush()
    return user


async def get_user(session: AsyncSession, user_id: int) -> User | None:
    result = await session.execute(select(User).where(User.user_id == user_id))
    return result.scalar_one_or_none()


async def has_active_consent(session: AsyncSession, user_id: int, docs_version: str) -> bool:
    result = await session.execute(
        select(Consent).where(
            Consent.user_id == user_id,
            Consent.docs_version == docs_version,
        )
    )
    return result.scalar_one_or_none() is not None


async def record_consent(
    session: AsyncSession, user_id: int, docs_version: str
) -> Consent:
    consent = Consent(user_id=user_id, docs_version=docs_version)
    session.add(consent)
    await session.flush()
    return consent


async def get_ticket(session: AsyncSession, ticket_id: int) -> Ticket | None:
    result = await session.execute(select(Ticket).where(Ticket.id == ticket_id))
    return result.scalar_one_or_none()


async def get_student_tickets(session: AsyncSession, student_id: int) -> list[Ticket]:
    result = await session.execute(
        select(Ticket).where(Ticket.student_id == student_id).order_by(Ticket.created_at.desc())
    )
    return list(result.scalars().all())


async def get_teacher_tickets(session: AsyncSession, teacher_user_id: int) -> list[Ticket]:
    result = await session.execute(
        select(Ticket)
        .where(Ticket.teacher_user_id == teacher_user_id)
        .order_by(Ticket.created_at.desc())
    )
    return list(result.scalars().all())


async def add_history(
    session: AsyncSession,
    ticket_id: int,
    actor_id: int,
    action: str,
    detail: str | None = None,
) -> TicketHistory:
    entry = TicketHistory(ticket_id=ticket_id, actor_id=actor_id, action=action, detail=detail)
    session.add(entry)
    await session.flush()
    return entry


async def add_journal(
    session: AsyncSession,
    actor_id: int,
    action: str,
    detail: str | None = None,
) -> Journal:
    entry = Journal(actor_id=actor_id, action=action, detail=detail)
    session.add(entry)
    await session.flush()
    return entry


async def get_pending_notifications(
    session: AsyncSession, target_user_id: int
) -> list[PendingNotification]:
    result = await session.execute(
        select(PendingNotification)
        .where(PendingNotification.target_user_id == target_user_id)
        .order_by(PendingNotification.created_at)
    )
    return list(result.scalars().all())


async def delete_pending_notification(session: AsyncSession, notification_id: int) -> None:
    result = await session.execute(
        select(PendingNotification).where(PendingNotification.id == notification_id)
    )
    notif = result.scalar_one_or_none()
    if notif:
        await session.delete(notif)
        await session.flush()


async def get_teacher_tickets_by_status(
    session: AsyncSession,
    teacher_user_id: int,
    statuses: list[TicketStatus],
) -> list[Ticket]:
    """Chronological FIFO order; no keyword-based prioritisation."""
    result = await session.execute(
        select(Ticket)
        .where(
            Ticket.teacher_user_id == teacher_user_id,
            Ticket.status.in_(statuses),
        )
        .order_by(Ticket.created_at)
    )
    return list(result.scalars().all())


async def get_active_message(session: AsyncSession, user_id: int) -> UserActiveMessage | None:
    result = await session.execute(
        select(UserActiveMessage).where(UserActiveMessage.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def set_active_message(session: AsyncSession, user_id: int, message_id: int) -> None:
    existing = await get_active_message(session, user_id)
    if existing:
        existing.message_id = message_id
        existing.updated_at = datetime.utcnow()
    else:
        session.add(UserActiveMessage(user_id=user_id, message_id=message_id))
    await session.flush()


async def get_ticket_by_dedup_key(session: AsyncSession, dedup_key: str) -> Ticket | None:
    result = await session.execute(select(Ticket).where(Ticket.dedup_key == dedup_key))
    return result.scalar_one_or_none()


async def create_ticket(
    session: AsyncSession,
    student_id: int,
    teacher_dir_id: str,
    teacher_user_id: int | None,
    category: str,
    text: str,
    dedup_key: str,
) -> Ticket:
    # number must not be NULL at INSERT time; set placeholder, replace after id is known
    ticket = Ticket(
        number=uuid.uuid4().hex,
        student_id=student_id,
        teacher_dir_id=teacher_dir_id,
        teacher_user_id=teacher_user_id,
        category=category,
        text=text,
        dedup_key=dedup_key,
    )
    session.add(ticket)
    await session.flush()  # populates ticket.id via RETURNING
    ticket.number = f"T-{ticket.id:06d}"
    await session.flush()  # UPDATE number to final value
    return ticket


async def get_teacher_name_extras(session: AsyncSession) -> dict[str, str]:
    """Returns {str(user_id): name} for DB teachers not covered by the static TEACHERS list."""
    from config import TEACHERS
    static_user_ids = {t.user_id for t in TEACHERS if t.user_id is not None}
    result = await session.execute(
        select(User.user_id, User.full_name, User.display_name, User.teacher_dir_id)
        .where(User.role == UserRole.teacher)
    )
    extras: dict[str, str] = {}
    for uid, full_name, display_name, teacher_dir_id in result:
        if uid not in static_user_ids:
            name = full_name or display_name
            # Index by synthetic dir_id (str(user_id)) and by teacher_dir_id if set
            extras[str(uid)] = name
            if teacher_dir_id:
                extras[teacher_dir_id] = name
    return extras


async def get_all_teacher_stubs(session: AsyncSession) -> list:
    """Returns merged teacher list: static TEACHERS + DB-registered teachers.

    DB teachers with teacher_dir_id matching a static entry update that entry's user_id.
    DB teachers without a static entry get a synthetic dir_id = str(user_id).
    """
    from config import TEACHERS, TeacherStub
    # Fresh copies of static entries (never mutate the module-level list)
    stubs: dict[str, TeacherStub] = {
        t.dir_id: TeacherStub(t.dir_id, t.name, t.department, t.user_id)
        for t in TEACHERS
    }
    result = await session.execute(
        select(User).where(User.role == UserRole.teacher, User.is_active == True)  # noqa: E712
    )
    for user in result.scalars():
        if user.teacher_dir_id and user.teacher_dir_id in stubs:
            # Link this user to the existing static entry
            stubs[user.teacher_dir_id].user_id = user.user_id
        else:
            # Synthetic entry; use str(user_id) as dir_id
            dir_id = str(user.user_id)
            if dir_id not in stubs:
                stubs[dir_id] = TeacherStub(
                    dir_id=dir_id,
                    name=user.full_name or user.display_name,
                    department="",
                    user_id=user.user_id,
                )
    return list(stubs.values())
