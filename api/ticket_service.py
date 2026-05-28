"""Shared ticket actions for API routes and bot handlers."""
from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from bot.notify import notify_student, notify_student_consultation, notify_teacher_message
from config import TEACHERS
from db.models import (
    Clarification,
    Consent,
    Consultation,
    ConsultationStatus,
    PendingNotification,
    Rating,
    Ticket,
    TicketHistory,
    TicketOutcome,
    TicketStatus,
    User,
    UserActiveMessage,
    UserRole,
)
from db.repo import add_history, add_journal, get_ticket


CLARIFICATION_TYPES = {
    "repo_link": "ссылка на репозиторий",
    "group_number": "номер группы",
    "error_screenshot": "скриншот ошибки",
    "lesson_topic": "тема занятия",
}

OUTCOME_LABELS = {
    TicketOutcome.resolved: "Решено",
    TicketOutcome.redirected: "Перенаправлено",
    TicketOutcome.rejected: "Отказано",
    TicketOutcome.consultation_scheduled: "Консультация назначена",
}

DELETE_STATS_NOTE = (
    "После удаления допускается сохранить только обезличенную статистику без текста обращений: "
    "количество закрытых/созданных записей и технические журнальные события без привязки к Max ID."
)


class TicketActionError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


async def get_ticket_for_actor(session: AsyncSession, ticket_id: int, user_id: int, role: UserRole):
    ticket = await get_ticket(session, ticket_id)
    if ticket is None:
        raise TicketActionError("Ticket not found", 404)
    if role == UserRole.student and ticket.student_id != user_id:
        raise TicketActionError("Forbidden", 403)
    if role == UserRole.teacher and ticket.teacher_user_id != user_id:
        raise TicketActionError("Forbidden", 403)
    if role not in (UserRole.student, UserRole.teacher, UserRole.admin, UserRole.moderator):
        raise TicketActionError("Forbidden", 403)
    return ticket


async def accept_ticket_action(session: AsyncSession, ticket_id: int, teacher_id: int):
    ticket = await get_ticket_for_actor(session, ticket_id, teacher_id, UserRole.teacher)
    if ticket.status != TicketStatus.new:
        raise TicketActionError("Ticket is not new", 409)
    ticket.status = TicketStatus.in_progress
    await session.flush()
    await add_history(session, ticket.id, teacher_id, "status_changed", "Принято в работу")
    await notify_student(
        session,
        ticket,
        f"**Обращение {ticket.number} принято в работу**\n\n"
        "Преподаватель взял ваш вопрос в обработку.",
    )
    return ticket


async def answer_ticket_action(session: AsyncSession, ticket_id: int, teacher_id: int, text: str):
    ticket = await get_ticket_for_actor(session, ticket_id, teacher_id, UserRole.teacher)
    if ticket.status == TicketStatus.closed:
        raise TicketActionError("Ticket is closed", 409)
    text = text.strip()
    if not text:
        raise TicketActionError("Answer text required", 422)
    await add_history(session, ticket.id, teacher_id, "answer", text)
    preview = text[:200] + ("…" if len(text) > 200 else "")
    await notify_student(session, ticket, f"**Ответ по обращению {ticket.number}**\n\n{preview}")
    return ticket


async def request_clarification_action(
    session: AsyncSession,
    ticket_id: int,
    teacher_id: int,
    types: list[str],
    comment: str | None,
):
    ticket = await get_ticket_for_actor(session, ticket_id, teacher_id, UserRole.teacher)
    if ticket.status == TicketStatus.closed:
        raise TicketActionError("Ticket is closed", 409)
    clean_types = []
    for type_id in types:
        if type_id not in CLARIFICATION_TYPES:
            raise TicketActionError(f"Unknown clarification type: {type_id}", 422)
        if type_id not in clean_types:
            clean_types.append(type_id)
    if not clean_types:
        raise TicketActionError("Clarification type required", 422)

    comment = comment.strip() if comment else None
    if comment and len(comment) > 300:
        raise TicketActionError("Comment is too long", 422)

    clarification = Clarification(
        ticket_id=ticket.id,
        types_json=json.dumps(clean_types, ensure_ascii=False),
        comment=comment,
    )
    session.add(clarification)
    ticket.status = TicketStatus.awaiting_clarification
    await session.flush()

    labels = ", ".join(CLARIFICATION_TYPES[t] for t in clean_types)
    detail = f"Запрошено уточнение: {labels}"
    if comment:
        detail += f". Комментарий: {comment}"
    await add_history(session, ticket.id, teacher_id, "clarification_requested", detail)

    text = f"**Нужно уточнение по обращению {ticket.number}**\n\n{labels}"
    if comment:
        text += f"\n\nКомментарий: {comment}"
    await notify_student(session, ticket, text)
    return ticket


async def answer_clarification_action(
    session: AsyncSession,
    ticket_id: int,
    student_id: int,
    text: str,
):
    ticket = await get_ticket_for_actor(session, ticket_id, student_id, UserRole.student)
    if ticket.status != TicketStatus.awaiting_clarification:
        raise TicketActionError("Ticket is not awaiting clarification", 409)
    text = text.strip()
    if not text:
        raise TicketActionError("Clarification answer required", 422)

    result = await session.execute(
        select(Clarification)
        .where(
            Clarification.ticket_id == ticket.id,
            Clarification.answered_at.is_(None),
        )
        .order_by(Clarification.asked_at.desc())
    )
    clarification = result.scalars().first()
    if clarification is None:
        clarification = Clarification(
            ticket_id=ticket.id,
            types_json="[]",
        )
        session.add(clarification)

    clarification.answer_text = text
    clarification.answered_at = datetime.utcnow()
    ticket.status = TicketStatus.in_progress
    await session.flush()
    await add_history(session, ticket.id, student_id, "clarification_answered", text)

    preview = text[:200] + ("…" if len(text) > 200 else "")
    await notify_teacher_message(
        session,
        ticket,
        ticket.teacher_user_id,
        f"**Студент ответил на уточнение по обращению {ticket.number}**\n\n{preview}",
    )
    return ticket


async def close_ticket_action(
    session: AsyncSession,
    ticket_id: int,
    teacher_id: int,
    outcome: TicketOutcome,
    reason: str | None = None,
):
    ticket = await get_ticket_for_actor(session, ticket_id, teacher_id, UserRole.teacher)
    if ticket.status == TicketStatus.closed:
        raise TicketActionError("Already closed", 409)
    reason = reason.strip() if reason else None
    if outcome == TicketOutcome.rejected and not reason:
        raise TicketActionError("Rejection reason required", 422)
    if reason and len(reason) > 500:
        raise TicketActionError("Reason is too long", 422)

    ticket.status = TicketStatus.closed
    ticket.outcome = outcome
    ticket.closed_at = datetime.utcnow()
    await session.flush()

    label = OUTCOME_LABELS[outcome]
    detail = f"Закрыто: {label}"
    if reason:
        detail += f". Причина: {reason}"
    await add_history(session, ticket.id, teacher_id, "status_changed", detail)

    text = f"**Обращение {ticket.number} закрыто**\nИтог: {label}"
    if reason:
        text += f"\nПричина: {reason}"
    await notify_student(session, ticket, text, include_rating=True)
    return ticket


def _parse_slot(raw: str) -> str:
    raw = raw.strip()
    if not raw:
        raise TicketActionError("Slot is required", 422)
    normalized = raw.replace(" ", "T")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise TicketActionError("Slot must be ISO datetime", 422) from exc
    return dt.replace(second=0, microsecond=0).isoformat()


async def offer_consultation_action(
    session: AsyncSession,
    ticket_id: int,
    teacher_id: int,
    slots: list[str],
):
    ticket = await get_ticket_for_actor(session, ticket_id, teacher_id, UserRole.teacher)
    if ticket.status == TicketStatus.closed:
        raise TicketActionError("Ticket is closed", 409)
    clean_slots = []
    for slot in slots:
        parsed = _parse_slot(slot)
        if parsed not in clean_slots:
            clean_slots.append(parsed)
    if not clean_slots:
        raise TicketActionError("At least one slot required", 422)

    result = await session.execute(select(Consultation).where(Consultation.ticket_id == ticket.id))
    consultation = result.scalar_one_or_none()
    if consultation is None:
        consultation = Consultation(ticket_id=ticket.id, slots_json=json.dumps(clean_slots, ensure_ascii=False))
        session.add(consultation)
    else:
        consultation.slots_json = json.dumps(clean_slots, ensure_ascii=False)
        consultation.chosen_slot = None
        consultation.status = ConsultationStatus.pending
    ticket.status = TicketStatus.assigned
    await session.flush()
    await add_history(session, ticket.id, teacher_id, "consultation_offered", "Слоты: " + ", ".join(clean_slots))
    await notify_student_consultation(session, ticket, clean_slots)
    return ticket


async def choose_consultation_slot_action(
    session: AsyncSession,
    ticket_id: int,
    student_id: int,
    slot: str,
):
    ticket = await get_ticket_for_actor(session, ticket_id, student_id, UserRole.student)
    if ticket.status != TicketStatus.assigned:
        raise TicketActionError("Ticket has no active consultation offer", 409)
    result = await session.execute(select(Consultation).where(Consultation.ticket_id == ticket.id))
    consultation = result.scalar_one_or_none()
    if consultation is None:
        raise TicketActionError("Consultation not found", 404)
    parsed = _parse_slot(slot)
    slots = json.loads(consultation.slots_json)
    if parsed not in slots:
        raise TicketActionError("Unknown slot", 422)
    consultation.chosen_slot = parsed
    consultation.status = ConsultationStatus.confirmed
    await session.flush()
    await add_history(session, ticket.id, student_id, "consultation_chosen", f"Выбран слот: {parsed}")
    await notify_teacher_message(
        session,
        ticket,
        ticket.teacher_user_id,
        f"**Студент выбрал консультацию по обращению {ticket.number}**\n\n{parsed}",
    )
    return ticket


async def close_consultation_due_action(session: AsyncSession, ticket_id: int, actor_id: int = 0):
    ticket = await get_ticket(session, ticket_id)
    if ticket is None:
        raise TicketActionError("Ticket not found", 404)
    if ticket.status == TicketStatus.closed:
        return ticket
    result = await session.execute(select(Consultation).where(Consultation.ticket_id == ticket.id))
    consultation = result.scalar_one_or_none()
    if consultation is None or consultation.status != ConsultationStatus.confirmed or not consultation.chosen_slot:
        raise TicketActionError("Consultation is not confirmed", 409)

    ticket.status = TicketStatus.closed
    ticket.outcome = TicketOutcome.consultation_scheduled
    ticket.closed_at = datetime.utcnow()
    await session.flush()
    await add_history(
        session,
        ticket.id,
        actor_id,
        "status_changed",
        f"Закрыто: консультация назначена ({consultation.chosen_slot})",
    )
    await notify_student(
        session,
        ticket,
        f"**Обращение {ticket.number} закрыто**\nИтог: Консультация назначена",
        include_rating=True,
    )
    return ticket


async def rate_ticket_action(
    session: AsyncSession,
    ticket_id: int,
    student_id: int,
    value: str,
    source: str | None = None,
):
    ticket = await get_ticket_for_actor(session, ticket_id, student_id, UserRole.student)
    if ticket.status != TicketStatus.closed:
        raise TicketActionError("Ticket is not closed", 409)
    if value not in ("helpful", "not_helpful"):
        raise TicketActionError("Invalid rating", 422)

    existing = await session.get(Rating, ticket.id)
    if existing:
        existing.value = value
        existing.updated_at = datetime.utcnow()
        existing.source = source
    else:
        session.add(Rating(
            ticket_id=ticket.id,
            student_user_id=student_id,
            value=value,
            created_at=datetime.utcnow(),
            source=source,
        ))
    await session.flush()
    return ticket


async def reassign_ticket_action(
    session: AsyncSession,
    ticket_id: int,
    moderator_id: int,
    teacher_dir_id: str,
):
    teacher = next((t for t in TEACHERS if t.dir_id == teacher_dir_id), None)
    if teacher is None:
        raise TicketActionError("Unknown teacher", 422)
    ticket = await get_ticket(session, ticket_id)
    if ticket is None:
        raise TicketActionError("Ticket not found", 404)
    if ticket.status == TicketStatus.closed:
        raise TicketActionError("Ticket is closed", 409)

    old_dir_id = ticket.teacher_dir_id
    old_user_id = ticket.teacher_user_id
    old_name = next((t.name for t in TEACHERS if t.dir_id == old_dir_id), old_dir_id)
    ticket.teacher_dir_id = teacher.dir_id
    ticket.teacher_user_id = teacher.user_id
    await session.flush()

    detail = f"Переназначено: {old_name} → {teacher.name}"
    await add_history(session, ticket.id, moderator_id, "reassigned", detail)
    await add_journal(session, moderator_id, "ticket_reassigned", f"{ticket.number}: {detail}")

    if old_user_id:
        await notify_teacher_message(
            session,
            ticket,
            old_user_id,
            f"**Обращение {ticket.number} переназначено**\n\nТеперь ответственный: {teacher.name}",
        )
    await notify_teacher_message(
        session,
        ticket,
        teacher.user_id,
        f"**Вам переназначено обращение {ticket.number}**\n\nКатегория: {ticket.category}",
    )
    await notify_student(
        session,
        ticket,
        f"**Обращение {ticket.number} переназначено**\n\nНовый преподаватель: {teacher.name}",
    )
    return ticket


async def account_delete_preview(session: AsyncSession, user_id: int) -> dict:
    student_tickets = list((await session.execute(select(Ticket).where(Ticket.student_id == user_id))).scalars().all())
    assigned_tickets = list((await session.execute(select(Ticket).where(Ticket.teacher_user_id == user_id))).scalars().all())
    consents = list((await session.execute(select(Consent).where(Consent.user_id == user_id))).scalars().all())
    pending = list((await session.execute(select(PendingNotification).where(PendingNotification.target_user_id == user_id))).scalars().all())
    active = await session.get(UserActiveMessage, user_id)
    return {
        "student_tickets": len(student_tickets),
        "assigned_tickets_unlinked": len(assigned_tickets),
        "consents": len(consents),
        "pending_notifications": len(pending),
        "active_message": 1 if active else 0,
        "items": [
            "профиль пользователя и роль в сервисе",
            "согласия на документы",
            "активное сообщение-экран и отложенные уведомления",
            "созданные вами тикеты: текст, история, уточнения, консультации и оценки",
            "ваши записи истории в тикетах других пользователей",
            "привязка вашего Max ID как преподавателя в назначенных тикетах",
        ],
        "stats_note": DELETE_STATS_NOTE,
    }


async def delete_account_action(session: AsyncSession, user_id: int) -> dict:
    preview = await account_delete_preview(session, user_id)
    ticket_ids = [
        t.id
        for t in (await session.execute(select(Ticket).where(Ticket.student_id == user_id))).scalars().all()
    ]
    if ticket_ids:
        await session.execute(delete(Clarification).where(Clarification.ticket_id.in_(ticket_ids)))
        await session.execute(delete(Consultation).where(Consultation.ticket_id.in_(ticket_ids)))
        await session.execute(delete(Rating).where(Rating.ticket_id.in_(ticket_ids)))
        await session.execute(delete(TicketHistory).where(TicketHistory.ticket_id.in_(ticket_ids)))
        await session.execute(delete(Ticket).where(Ticket.id.in_(ticket_ids)))
    await session.execute(delete(TicketHistory).where(TicketHistory.actor_id == user_id))
    await session.execute(update(Ticket).where(Ticket.teacher_user_id == user_id).values(teacher_user_id=None))
    await session.execute(delete(Consent).where(Consent.user_id == user_id))
    await session.execute(delete(PendingNotification).where(PendingNotification.target_user_id == user_id))
    await session.execute(delete(UserActiveMessage).where(UserActiveMessage.user_id == user_id))
    await session.execute(delete(User).where(User.user_id == user_id))
    await add_journal(session, 0, "account_deleted", f"user_id={user_id}; student_tickets={preview['student_tickets']}")
    await session.flush()
    return preview
