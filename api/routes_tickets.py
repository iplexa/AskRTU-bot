"""API тикетов и справочников."""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.chat_service import get_unread_counts
from api.deps import CurrentUser, current_user, get_session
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
from bot.notify import notify_teacher
from config import TEACHERS
from db.models import Clarification, Consultation, Rating, Ticket, TicketHistory, TicketOutcome, TicketStatus, UserRole
from db.repo import (
    add_history,
    create_ticket,
    get_all_teacher_stubs,
    get_student_tickets,
    get_teacher_name_extras,
    get_teacher_tickets,
    get_teacher_tickets_by_status,
    get_ticket,
    get_ticket_by_dedup_key,
)
from presentation.screens import ticket_actions

log = logging.getLogger(__name__)
router = APIRouter()

ALLOWED_CATEGORIES = {
    "Лабораторные работы",
    "Проект",
    "Доступы",
    "Оценивание",
    "Пересдача",
    "Прочее",
}


# ── Schemas ──────────────────────────────────────────────────────────────────

class TeacherOut(BaseModel):
    dir_id: str
    name: str
    department: str


class TicketCreate(BaseModel):
    teacher_dir_id: str
    category: str
    text: str
    dedup_key: str


class HistoryEntryOut(BaseModel):
    ts: str
    actor_id: int
    action: str
    detail: str | None = None


class TicketListItem(BaseModel):
    id: int
    number: str
    teacher_name: str
    category: str
    status: str
    created_at: str
    unread_count: int = 0


class ClarificationOut(BaseModel):
    types: list[str]
    type_labels: list[str]
    comment: str | None = None
    asked_at: str
    answered_at: str | None = None
    answer_text: str | None = None


class ConsultationOut(BaseModel):
    slots: list[str]
    chosen_slot: str | None = None
    status: str | None = None


class TicketDetail(BaseModel):
    id: int
    number: str
    teacher_name: str
    category: str
    text: str
    status: str
    outcome: str | None = None
    rating: str | None = None
    created_at: str
    history: list[HistoryEntryOut]
    actions: list[str]
    clarifications: list[ClarificationOut] = Field(default_factory=list)
    consultation: ConsultationOut | None = None


class AnswerCreate(BaseModel):
    text: str


class ClarificationCreate(BaseModel):
    types: list[str]
    comment: str | None = None


class CloseCreate(BaseModel):
    outcome: TicketOutcome
    reason: str | None = None


class RatingCreate(BaseModel):
    value: str  # "helpful" or "not_helpful"


class ConsultationOfferCreate(BaseModel):
    slots: list[str]


class ConsultationChooseCreate(BaseModel):
    slot: str


class ReassignCreate(BaseModel):
    teacher_dir_id: str


class AccountDeletePreview(BaseModel):
    student_tickets: int
    assigned_tickets_unlinked: int
    consents: int
    pending_notifications: int
    active_message: int
    items: list[str]
    stats_note: str


class ModerationTicket(BaseModel):
    id: int
    number: str
    category: str
    status: str
    teacher_dir_id: str
    teacher_name: str
    created_at: str


# ── Helpers ──────────────────────────────────────────────────────────────────

def _teacher_name(dir_id: str, extras: dict[str, str] | None = None) -> str:
    for t in TEACHERS:
        if t.dir_id == dir_id:
            return t.name
    if extras and dir_id in extras:
        return extras[dir_id]
    return dir_id


async def _load_history(session: AsyncSession, ticket_id: int) -> list[TicketHistory]:
    result = await session.execute(
        select(TicketHistory)
        .where(TicketHistory.ticket_id == ticket_id)
        .order_by(TicketHistory.ts)
    )
    return list(result.scalars().all())


async def _load_clarifications(session: AsyncSession, ticket_id: int) -> list[Clarification]:
    result = await session.execute(
        select(Clarification)
        .where(Clarification.ticket_id == ticket_id)
        .order_by(Clarification.asked_at)
    )
    return list(result.scalars().all())


async def _load_rating(session: AsyncSession, ticket_id: int) -> Rating | None:
    return await session.get(Rating, ticket_id)


async def _load_consultation(session: AsyncSession, ticket_id: int) -> Consultation | None:
    result = await session.execute(select(Consultation).where(Consultation.ticket_id == ticket_id))
    return result.scalar_one_or_none()


def _raise_action_error(exc: TicketActionError) -> None:
    raise HTTPException(exc.status_code, detail=exc.message)


def _ticket_detail(
    ticket,
    history: list[TicketHistory],
    role: UserRole,
    clarifications: list[Clarification] | None = None,
    rating: Rating | None = None,
    consultation: Consultation | None = None,
    extras: dict[str, str] | None = None,
) -> TicketDetail:
    clarification_items = []
    for c in clarifications or []:
        type_ids = json.loads(c.types_json)
        clarification_items.append(
            ClarificationOut(
                types=type_ids,
                type_labels=[CLARIFICATION_TYPES.get(type_id, type_id) for type_id in type_ids],
                comment=c.comment,
                asked_at=c.asked_at.isoformat(),
                answered_at=c.answered_at.isoformat() if c.answered_at else None,
                answer_text=c.answer_text,
            )
        )
    return TicketDetail(
        id=ticket.id,
        number=ticket.number,
        teacher_name=_teacher_name(ticket.teacher_dir_id, extras),
        category=ticket.category,
        text=ticket.text,
        status=ticket.status.value,
        outcome=ticket.outcome.value if ticket.outcome else None,
        rating=rating.value if rating else None,
        created_at=ticket.created_at.isoformat(),
        history=[
            HistoryEntryOut(
                ts=h.ts.isoformat(),
                actor_id=h.actor_id,
                action=h.action,
                detail=h.detail,
            )
            for h in history
        ],
        actions=[a.id for a in ticket_actions(ticket.status, role)],
        clarifications=clarification_items,
        consultation=ConsultationOut(
            slots=json.loads(consultation.slots_json),
            chosen_slot=consultation.chosen_slot,
            status=consultation.status.value,
        ) if consultation else None,
    )




def _ticket_list_item(t, extras: dict[str, str] | None = None, unread: int = 0) -> TicketListItem:
    return TicketListItem(
        id=t.id,
        number=t.number,
        teacher_name=_teacher_name(t.teacher_dir_id, extras),
        category=t.category,
        status=t.status.value,
        created_at=t.created_at.isoformat(),
        unread_count=unread,
    )


async def _get_ticket_for_teacher(session: AsyncSession, ticket_id: int, teacher_user_id: int):
    ticket = await get_ticket(session, ticket_id)
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    if ticket.teacher_user_id != teacher_user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return ticket


async def _detail_for_role(
    session: AsyncSession,
    ticket,
    role: UserRole,
    extras: dict[str, str] | None = None,
) -> TicketDetail:
    return _ticket_detail(
        ticket,
        await _load_history(session, ticket.id),
        role,
        await _load_clarifications(session, ticket.id),
        await _load_rating(session, ticket.id),
        await _load_consultation(session, ticket.id),
        extras=extras,
    )


# ── Teachers ─────────────────────────────────────────────────────────────────

@router.get("/api/teachers", response_model=list[TeacherOut])
async def list_teachers(
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    stubs = await get_all_teacher_stubs(session)
    return [TeacherOut(dir_id=t.dir_id, name=t.name, department=t.department) for t in stubs]


# ── Teacher queues ────────────────────────────────────────────────────────────

@router.get("/api/queue", response_model=list[TicketListItem])
async def teacher_queue(
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    cu.require_role(UserRole.teacher)
    extras = await get_teacher_name_extras(session)
    tickets = await get_teacher_tickets_by_status(session, cu.user_id, [TicketStatus.new])
    unread = await get_unread_counts(session, cu.user_id, [t.id for t in tickets])
    return [_ticket_list_item(t, extras, unread.get(t.id, 0)) for t in tickets]


@router.get("/api/tickets/active", response_model=list[TicketListItem])
async def teacher_active(
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    cu.require_role(UserRole.teacher)
    extras = await get_teacher_name_extras(session)
    statuses = [TicketStatus.in_progress, TicketStatus.awaiting_clarification, TicketStatus.assigned]
    tickets = await get_teacher_tickets_by_status(session, cu.user_id, statuses)
    unread = await get_unread_counts(session, cu.user_id, [t.id for t in tickets])
    return [_ticket_list_item(t, extras, unread.get(t.id, 0)) for t in tickets]


@router.get("/api/tickets/closed", response_model=list[TicketListItem])
async def teacher_closed(
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    cu.require_role(UserRole.teacher)
    extras = await get_teacher_name_extras(session)
    tickets = await get_teacher_tickets_by_status(session, cu.user_id, [TicketStatus.closed])
    unread = await get_unread_counts(session, cu.user_id, [t.id for t in tickets])
    return [_ticket_list_item(t, extras, unread.get(t.id, 0)) for t in tickets]


# ── Tickets ───────────────────────────────────────────────────────────────────
# /mine, /active, /closed MUST be declared before /{ticket_id}.

@router.get("/api/tickets/mine", response_model=list[TicketListItem])
async def my_tickets(
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    if cu.role == UserRole.student:
        tickets = await get_student_tickets(session, cu.user_id)
    elif cu.role == UserRole.teacher:
        tickets = await get_teacher_tickets(session, cu.user_id)
    else:
        tickets = []

    extras = await get_teacher_name_extras(session)
    unread = await get_unread_counts(session, cu.user_id, [t.id for t in tickets])
    return [_ticket_list_item(t, extras, unread.get(t.id, 0)) for t in tickets]


@router.post("/api/tickets")
async def create_ticket_endpoint(
    body: TicketCreate,
    response: Response,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> TicketDetail:
    cu.require_role(UserRole.student)

    stubs = await get_all_teacher_stubs(session)
    teacher = next((t for t in stubs if t.dir_id == body.teacher_dir_id), None)
    if teacher is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unknown teacher")

    if body.category not in ALLOWED_CATEGORIES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unknown category")

    if not body.text.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Text required")

    extras = await get_teacher_name_extras(session)
    existing = await get_ticket_by_dedup_key(session, body.dedup_key)
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return await _detail_for_role(session, existing, cu.role, extras)

    ticket = await create_ticket(
        session,
        student_id=cu.user_id,
        teacher_dir_id=body.teacher_dir_id,
        teacher_user_id=teacher.user_id,
        category=body.category,
        text=body.text.strip(),
        dedup_key=body.dedup_key,
    )
    await add_history(session, ticket.id, cu.user_id, "created", f"Категория: {body.category}")
    await notify_teacher(session, ticket, cu.user.full_name or cu.user.display_name, teacher)

    response.status_code = status.HTTP_201_CREATED
    return await _detail_for_role(session, ticket, cu.role, extras)


@router.get("/api/tickets/{ticket_id}", response_model=TicketDetail)
async def get_ticket_detail(
    ticket_id: int,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    ticket = await get_ticket(session, ticket_id)
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ticket not found")

    if cu.role == UserRole.student and ticket.student_id != cu.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Forbidden")
    if cu.role == UserRole.teacher and ticket.teacher_user_id != cu.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Forbidden")
    if cu.role == UserRole.moderator:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Forbidden")

    extras = await get_teacher_name_extras(session)
    return await _detail_for_role(session, ticket, cu.role, extras)


# ── Teacher actions ───────────────────────────────────────────────────────────

@router.post("/api/tickets/{ticket_id}/accept")
async def accept_ticket(
    ticket_id: int,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> TicketDetail:
    cu.require_role(UserRole.teacher)
    extras = await get_teacher_name_extras(session)
    try:
        ticket = await accept_ticket_action(session, ticket_id, cu.user_id)
    except TicketActionError as exc:
        _raise_action_error(exc)
    return await _detail_for_role(session, ticket, cu.role, extras)


@router.post("/api/tickets/{ticket_id}/answer")
async def answer_ticket(
    ticket_id: int,
    body: AnswerCreate,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> TicketDetail:
    cu.require_role(UserRole.teacher)
    extras = await get_teacher_name_extras(session)
    try:
        ticket = await answer_ticket_action(session, ticket_id, cu.user_id, body.text)
    except TicketActionError as exc:
        _raise_action_error(exc)
    return await _detail_for_role(session, ticket, cu.role, extras)


@router.post("/api/tickets/{ticket_id}/clarify")
async def clarify_ticket(
    ticket_id: int,
    body: ClarificationCreate,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> TicketDetail:
    cu.require_role(UserRole.teacher)
    extras = await get_teacher_name_extras(session)
    try:
        ticket = await request_clarification_action(
            session, ticket_id, cu.user_id, body.types, body.comment
        )
    except TicketActionError as exc:
        _raise_action_error(exc)
    return await _detail_for_role(session, ticket, cu.role, extras)


@router.post("/api/tickets/{ticket_id}/clarify/answer")
async def answer_clarification(
    ticket_id: int,
    body: AnswerCreate,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> TicketDetail:
    cu.require_role(UserRole.student)
    extras = await get_teacher_name_extras(session)
    try:
        ticket = await answer_clarification_action(session, ticket_id, cu.user_id, body.text)
    except TicketActionError as exc:
        _raise_action_error(exc)
    return await _detail_for_role(session, ticket, cu.role, extras)


@router.post("/api/tickets/{ticket_id}/close")
async def close_ticket(
    ticket_id: int,
    body: CloseCreate,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> TicketDetail:
    cu.require_role(UserRole.teacher)
    extras = await get_teacher_name_extras(session)
    try:
        ticket = await close_ticket_action(session, ticket_id, cu.user_id, body.outcome, body.reason)
    except TicketActionError as exc:
        _raise_action_error(exc)
    return await _detail_for_role(session, ticket, cu.role, extras)


@router.post("/api/tickets/{ticket_id}/rating")
async def rate_ticket(
    ticket_id: int,
    body: RatingCreate,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> TicketDetail:
    cu.require_role(UserRole.student)
    extras = await get_teacher_name_extras(session)
    try:
        ticket = await rate_ticket_action(session, ticket_id, cu.user_id, body.value, source="miniapp")
    except TicketActionError as exc:
        _raise_action_error(exc)
    return await _detail_for_role(session, ticket, cu.role, extras)


@router.post("/api/tickets/{ticket_id}/consultation/offer")
async def offer_consultation(
    ticket_id: int,
    body: ConsultationOfferCreate,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> TicketDetail:
    cu.require_role(UserRole.teacher)
    extras = await get_teacher_name_extras(session)
    try:
        ticket = await offer_consultation_action(session, ticket_id, cu.user_id, body.slots)
    except TicketActionError as exc:
        _raise_action_error(exc)
    return await _detail_for_role(session, ticket, cu.role, extras)


@router.post("/api/tickets/{ticket_id}/consultation/choose")
async def choose_consultation(
    ticket_id: int,
    body: ConsultationChooseCreate,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> TicketDetail:
    cu.require_role(UserRole.student)
    extras = await get_teacher_name_extras(session)
    try:
        ticket = await choose_consultation_slot_action(session, ticket_id, cu.user_id, body.slot)
    except TicketActionError as exc:
        _raise_action_error(exc)
    schedule_consultation_close(ticket.id, body.slot)
    return await _detail_for_role(session, ticket, cu.role, extras)


@router.post("/api/tickets/{ticket_id}/consultation/close-now")
async def close_consultation_now(
    ticket_id: int,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> TicketDetail:
    cu.require_role(UserRole.teacher)
    extras = await get_teacher_name_extras(session)
    ticket = await get_ticket(session, ticket_id)
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    if ticket.teacher_user_id != cu.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Forbidden")
    try:
        ticket = await close_consultation_due_action(session, ticket_id, cu.user_id)
    except TicketActionError as exc:
        _raise_action_error(exc)
    return await _detail_for_role(session, ticket, cu.role, extras)


# ── Moderation ────────────────────────────────────────────────────────────────

@router.get("/api/moderation/queue", response_model=list[ModerationTicket])
async def moderation_queue(
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    cu.require_role(UserRole.moderator)
    result = await session.execute(
        select(Ticket)
        .where(Ticket.status != TicketStatus.closed)
        .order_by(Ticket.created_at)
    )
    tickets = list(result.scalars().all())
    return [
        ModerationTicket(
            id=t.id,
            number=t.number,
            category=t.category,
            status=t.status.value,
            teacher_dir_id=t.teacher_dir_id,
            teacher_name=_teacher_name(t.teacher_dir_id),
            created_at=t.created_at.isoformat(),
        )
        for t in tickets
    ]


@router.post("/api/tickets/{ticket_id}/reassign")
async def reassign_ticket(
    ticket_id: int,
    body: ReassignCreate,
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    cu.require_role(UserRole.moderator)
    try:
        ticket = await reassign_ticket_action(session, ticket_id, cu.user_id, body.teacher_dir_id)
    except TicketActionError as exc:
        _raise_action_error(exc)
    return {
        "id": ticket.id,
        "teacher_dir_id": ticket.teacher_dir_id,
        "teacher_name": _teacher_name(ticket.teacher_dir_id),
    }


# ── Account deletion ─────────────────────────────────────────────────────────

@router.get("/api/account/delete/preview", response_model=AccountDeletePreview)
async def account_delete_preview_endpoint(
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    return await account_delete_preview(session, cu.user_id)


@router.post("/api/account/delete", response_model=AccountDeletePreview)
async def account_delete_endpoint(
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    return await delete_account_action(session, cu.user_id)
