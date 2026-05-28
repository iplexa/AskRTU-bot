"""Admin REST API — accepts X-Max-Init-Data (mini-app) or X-Admin-Secret (browser)."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_session
from api.registration_service import (
    RegistrationError,
    create_teacher_invite,
    invite_status,
    normalize_phone,
    revoke_teacher_invite,
)
from config import TEACHERS, settings
from db.repo import add_history, add_journal, get_all_teacher_stubs, get_or_create_user
from db.models import (
    PendingNotification,
    TeacherInvite,
    Ticket,
    TicketHistory,
    TicketOutcome,
    TicketStatus,
    User,
    UserRole,
)
from security import validate_init_data

router = APIRouter(prefix="/api/admin")


async def _require_admin(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> int:
    """Returns actor_id (0 for secret-auth). Accepts X-Admin-Secret or X-Max-Init-Data."""
    secret = request.headers.get("X-Admin-Secret")
    if secret:
        if not settings.ADMIN_SECRET or secret != settings.ADMIN_SECRET:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Invalid admin secret")
        return 0

    init_data = request.headers.get("X-Max-Init-Data")
    if not init_data:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    webapp_user = validate_init_data(init_data)
    if webapp_user.user_id in settings.admin_ids:
        user = await get_or_create_user(
            session, webapp_user.user_id, webapp_user.display_name, UserRole.admin, force_role=True
        )
        return user.user_id

    user = (await session.execute(select(User).where(User.user_id == webapp_user.user_id))).scalar_one_or_none()
    if user is None or user.role != UserRole.admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Admin only")
    return user.user_id


def _teacher_name(dir_id: str) -> str:
    for t in TEACHERS:
        if t.dir_id == dir_id:
            return t.name
    return dir_id


# ── Schemas ───────────────────────────────────────────────────────────────────

class StatsOut(BaseModel):
    users_total: int
    users_by_role: dict[str, int]
    tickets_total: int
    tickets_by_status: dict[str, int]
    tickets_today: int
    pending_notifications: int


class UserListItem(BaseModel):
    user_id: int
    display_name: str
    full_name: Optional[str] = None
    phone: Optional[str] = None
    student_group: Optional[str] = None
    max_id: Optional[int] = None
    is_active: bool = True
    role: str
    registered_at: str
    tickets_count: int


class UserListOut(BaseModel):
    items: list[UserListItem]
    total: int
    page: int
    pages: int


class RoleUpdate(BaseModel):
    role: str


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    max_id: Optional[int] = None
    is_active: Optional[bool] = None
    student_group: Optional[str] = None


class TeacherInviteCreate(BaseModel):
    teacher_full_name: str
    target_max_id: Optional[int] = None
    expires_at: str
    comment: Optional[str] = None


class TeacherInviteOut(BaseModel):
    id: int
    token: str
    invite_url: str
    teacher_full_name: str
    target_max_id: Optional[int] = None
    created_by_admin_id: int
    created_at: str
    expires_at: str
    used_at: Optional[str] = None
    used_by_user_id: Optional[int] = None
    revoked_at: Optional[str] = None
    comment: Optional[str] = None
    status: str


class AdminTicketListItem(BaseModel):
    id: int
    number: str
    status: str
    outcome: Optional[str] = None
    category: str
    student_name: str
    teacher_name: str
    teacher_dir_id: str
    created_at: str
    updated_at: str


class AdminTicketListOut(BaseModel):
    items: list[AdminTicketListItem]
    total: int
    page: int
    pages: int


class AdminTicketDetail(BaseModel):
    id: int
    number: str
    status: str
    outcome: Optional[str] = None
    category: str
    text: str
    student_id: int
    student_name: str
    teacher_dir_id: str
    teacher_name: str
    teacher_user_id: Optional[int] = None
    created_at: str
    updated_at: str
    closed_at: Optional[str] = None
    history: list[dict]


class ReassignBody(BaseModel):
    teacher_dir_id: str


class TeacherStats(BaseModel):
    dir_id: str
    name: str
    department: str
    user_id: Optional[int] = None
    tickets_new: int
    tickets_active: int
    tickets_closed: int


class PendingOut(BaseModel):
    id: int
    target_user_id: int
    payload: str
    created_at: str


def _invite_out(invite: TeacherInvite) -> TeacherInviteOut:
    token_param = f"invite_{invite.token}"
    invite_url = f"https://max.ru/{settings.BOT_USERNAME}?start={token_param}"
    return TeacherInviteOut(
        id=invite.id,
        token=invite.token,
        invite_url=invite_url,
        teacher_full_name=invite.teacher_full_name,
        target_max_id=invite.target_max_id,
        created_by_admin_id=invite.created_by_admin_id,
        created_at=invite.created_at.isoformat(),
        expires_at=invite.expires_at.isoformat(),
        used_at=invite.used_at.isoformat() if invite.used_at else None,
        used_by_user_id=invite.used_by_user_id,
        revoked_at=invite.revoked_at.isoformat() if invite.revoked_at else None,
        comment=invite.comment,
        status=invite_status(invite),
    )


def _parse_dt(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid datetime")


# ── Stats ─────────────────────────────────────────────────────────────────────

@router.get("/stats", response_model=StatsOut)
async def admin_stats(
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    users_total = (await session.execute(select(func.count()).select_from(User))).scalar_one()
    roles_result = await session.execute(select(User.role, func.count()).group_by(User.role))
    users_by_role = {r.value: c for r, c in roles_result.all()}

    tickets_total = (await session.execute(select(func.count()).select_from(Ticket))).scalar_one()
    statuses_result = await session.execute(select(Ticket.status, func.count()).group_by(Ticket.status))
    tickets_by_status = {s.value: c for s, c in statuses_result.all()}

    today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    tickets_today = (await session.execute(
        select(func.count()).select_from(Ticket).where(Ticket.created_at >= today)
    )).scalar_one()

    pending = (await session.execute(select(func.count()).select_from(PendingNotification))).scalar_one()

    return StatsOut(
        users_total=users_total,
        users_by_role=users_by_role,
        tickets_total=tickets_total,
        tickets_by_status=tickets_by_status,
        tickets_today=tickets_today,
        pending_notifications=pending,
    )


# ── Users ─────────────────────────────────────────────────────────────────────

@router.get("/users", response_model=UserListOut)
async def admin_users(
    search: str = "",
    role: str = "",
    page: int = 1,
    limit: int = 20,
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    q = select(User)
    if search:
        q = q.where(or_(
            User.full_name.ilike(f"%{search}%"),
            User.display_name.ilike(f"%{search}%"),
        ))
    if role:
        try:
            q = q.where(User.role == UserRole(role))
        except ValueError:
            pass

    total = (await session.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    q = q.order_by(User.registered_at.desc()).offset((page - 1) * limit).limit(limit)
    users = list((await session.execute(q)).scalars().all())

    items = []
    for u in users:
        ticket_count = (await session.execute(
            select(func.count()).select_from(Ticket).where(Ticket.student_id == u.user_id)
        )).scalar_one()
        items.append(UserListItem(
            user_id=u.user_id,
            display_name=u.full_name or u.display_name,
            full_name=u.full_name,
            phone=u.phone,
            student_group=u.student_group,
            max_id=u.max_id,
            is_active=u.is_active,
            role=u.role.value,
            registered_at=u.registered_at.isoformat(),
            tickets_count=ticket_count,
        ))

    pages = max(1, (total + limit - 1) // limit)
    return UserListOut(items=items, total=total, page=page, pages=pages)


@router.put("/users/{user_id}/role")
async def admin_set_user_role(
    user_id: int,
    body: RoleUpdate,
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    try:
        new_role = UserRole(body.role)
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid role")

    user = (await session.execute(select(User).where(User.user_id == user_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="User not found")

    user.role = new_role
    await session.flush()
    await add_journal(session, actor_id, "admin_role_changed", f"user_id={user.user_id}; role={new_role.value}")
    return {"user_id": user.user_id, "role": user.role.value}


@router.put("/users/{user_id}")
async def admin_update_user(
    user_id: int,
    body: UserUpdate,
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    user = (await session.execute(select(User).where(User.user_id == user_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="User not found")
    if body.full_name is not None:
        user.full_name = body.full_name.strip() or None
        if user.full_name:
            user.display_name = user.full_name
    if body.phone is not None:
        try:
            user.phone = normalize_phone(body.phone) if body.phone.strip() else None
        except RegistrationError as exc:
            raise HTTPException(exc.status_code, detail=exc.message)
        user.phone_confirmed_at = datetime.utcnow() if user.phone else None
    if body.max_id is not None:
        user.max_id = body.max_id
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.student_group is not None:
        user.student_group = body.student_group.strip() or None
    await session.flush()
    await add_journal(session, actor_id, "admin_user_updated", f"user_id={user.user_id}")
    return {"user_id": user.user_id}


# ── Tickets ───────────────────────────────────────────────────────────────────

@router.get("/tickets", response_model=AdminTicketListOut)
async def admin_tickets(
    status_filter: str = "",
    teacher_dir_id: str = "",
    page: int = 1,
    limit: int = 20,
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    q = select(Ticket)
    if status_filter:
        try:
            q = q.where(Ticket.status == TicketStatus(status_filter))
        except ValueError:
            pass
    if teacher_dir_id:
        q = q.where(Ticket.teacher_dir_id == teacher_dir_id)

    total = (await session.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    q = q.order_by(Ticket.created_at.desc()).offset((page - 1) * limit).limit(limit)
    tickets = list((await session.execute(q)).scalars().all())

    student_ids = list({t.student_id for t in tickets})
    students: dict[int, str] = {}
    if student_ids:
        for u in (await session.execute(select(User).where(User.user_id.in_(student_ids)))).scalars():
            students[u.user_id] = u.full_name or u.display_name

    items = [
        AdminTicketListItem(
            id=t.id,
            number=t.number,
            status=t.status.value,
            outcome=t.outcome.value if t.outcome else None,
            category=t.category,
            student_name=students.get(t.student_id, str(t.student_id)),
            teacher_name=_teacher_name(t.teacher_dir_id),
            teacher_dir_id=t.teacher_dir_id,
            created_at=t.created_at.isoformat(),
            updated_at=t.updated_at.isoformat(),
        )
        for t in tickets
    ]

    pages = max(1, (total + limit - 1) // limit)
    return AdminTicketListOut(items=items, total=total, page=page, pages=pages)


@router.get("/tickets/{ticket_id}", response_model=AdminTicketDetail)
async def admin_ticket_detail(
    ticket_id: int,
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    ticket = (await session.execute(select(Ticket).where(Ticket.id == ticket_id))).scalar_one_or_none()
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ticket not found")

    student = (await session.execute(select(User).where(User.user_id == ticket.student_id))).scalar_one_or_none()
    history = list((await session.execute(
        select(TicketHistory).where(TicketHistory.ticket_id == ticket_id).order_by(TicketHistory.ts)
    )).scalars().all())

    return AdminTicketDetail(
        id=ticket.id,
        number=ticket.number,
        status=ticket.status.value,
        outcome=ticket.outcome.value if ticket.outcome else None,
        category=ticket.category,
        text=ticket.text,
        student_id=ticket.student_id,
        student_name=(student.full_name or student.display_name) if student else str(ticket.student_id),
        teacher_dir_id=ticket.teacher_dir_id,
        teacher_name=_teacher_name(ticket.teacher_dir_id),
        teacher_user_id=ticket.teacher_user_id,
        created_at=ticket.created_at.isoformat(),
        updated_at=ticket.updated_at.isoformat(),
        closed_at=ticket.closed_at.isoformat() if ticket.closed_at else None,
        history=[
            {"ts": h.ts.isoformat(), "actor_id": h.actor_id, "action": h.action, "detail": h.detail}
            for h in history
        ],
    )


@router.post("/tickets/{ticket_id}/close")
async def admin_close_ticket(
    ticket_id: int,
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    ticket = (await session.execute(select(Ticket).where(Ticket.id == ticket_id))).scalar_one_or_none()
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    if ticket.status == TicketStatus.closed:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Already closed")

    ticket.status = TicketStatus.closed
    ticket.outcome = TicketOutcome.resolved
    ticket.closed_at = datetime.utcnow()
    await session.flush()
    await add_history(session, ticket.id, actor_id, "status_changed", "Закрыто администратором")
    return {"id": ticket.id, "status": ticket.status.value}


@router.put("/tickets/{ticket_id}/reassign")
async def admin_reassign_ticket(
    ticket_id: int,
    body: ReassignBody,
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    teacher = next((t for t in TEACHERS if t.dir_id == body.teacher_dir_id), None)
    if teacher is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unknown teacher")

    ticket = (await session.execute(select(Ticket).where(Ticket.id == ticket_id))).scalar_one_or_none()
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ticket not found")

    old_name = _teacher_name(ticket.teacher_dir_id)
    ticket.teacher_dir_id = body.teacher_dir_id
    ticket.teacher_user_id = teacher.user_id
    await session.flush()
    await add_history(
        session, ticket.id, actor_id, "status_changed",
        f"Переназначено: {old_name} → {teacher.name}",
    )
    return {"id": ticket.id, "teacher_dir_id": ticket.teacher_dir_id}


# ── Teachers ──────────────────────────────────────────────────────────────────

class LinkUserBody(BaseModel):
    user_id: int


@router.put("/teachers/{dir_id}/link-user")
async def admin_link_teacher_user(
    dir_id: str,
    body: LinkUserBody,
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    """Link a Max user_id to a teacher dir_id. Creates a User record if needed."""
    stubs = await get_all_teacher_stubs(session)
    stub = next((t for t in stubs if t.dir_id == dir_id), None)
    if stub is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Teacher not found")

    user = (await session.execute(select(User).where(User.user_id == body.user_id))).scalar_one_or_none()
    if user is None:
        user = User(
            user_id=body.user_id,
            max_id=body.user_id,
            display_name=stub.name,
            full_name=stub.name,
            role=UserRole.teacher,
        )
        session.add(user)
    else:
        user.role = UserRole.teacher
    user.teacher_dir_id = dir_id
    await session.flush()
    await add_journal(session, actor_id, "admin_teacher_linked", f"dir_id={dir_id} user_id={body.user_id}")
    return {"dir_id": dir_id, "user_id": body.user_id}


@router.get("/teachers", response_model=list[TeacherStats])
async def admin_teachers(
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    active_statuses = [TicketStatus.in_progress, TicketStatus.awaiting_clarification, TicketStatus.assigned]
    stubs = await get_all_teacher_stubs(session)
    result = []
    for t in stubs:
        new_count = (await session.execute(
            select(func.count()).select_from(Ticket).where(
                Ticket.teacher_dir_id == t.dir_id, Ticket.status == TicketStatus.new)
        )).scalar_one()
        active_count = (await session.execute(
            select(func.count()).select_from(Ticket).where(
                Ticket.teacher_dir_id == t.dir_id, Ticket.status.in_(active_statuses))
        )).scalar_one()
        closed_count = (await session.execute(
            select(func.count()).select_from(Ticket).where(
                Ticket.teacher_dir_id == t.dir_id, Ticket.status == TicketStatus.closed)
        )).scalar_one()
        result.append(TeacherStats(
            dir_id=t.dir_id, name=t.name, department=t.department, user_id=t.user_id,
            tickets_new=new_count, tickets_active=active_count, tickets_closed=closed_count,
        ))
    return result


@router.get("/teacher-invites", response_model=list[TeacherInviteOut])
async def admin_teacher_invites(
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    invites = list((await session.execute(
        select(TeacherInvite).order_by(TeacherInvite.created_at.desc())
    )).scalars().all())
    return [_invite_out(invite) for invite in invites]


@router.post("/teacher-invites", response_model=TeacherInviteOut)
async def admin_create_teacher_invite(
    body: TeacherInviteCreate,
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    try:
        invite = await create_teacher_invite(
            session=session,
            admin_id=actor_id,
            teacher_full_name=body.teacher_full_name,
            target_max_id=body.target_max_id,
            expires_at=_parse_dt(body.expires_at),
            comment=body.comment,
        )
    except RegistrationError as exc:
        raise HTTPException(exc.status_code, detail=exc.message)
    return _invite_out(invite)


@router.post("/teacher-invites/{invite_id}/revoke", response_model=TeacherInviteOut)
async def admin_revoke_teacher_invite(
    invite_id: int,
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    try:
        invite = await revoke_teacher_invite(session, invite_id, actor_id)
    except RegistrationError as exc:
        raise HTTPException(exc.status_code, detail=exc.message)
    return _invite_out(invite)


# ── Pending notifications ─────────────────────────────────────────────────────

@router.get("/pending", response_model=list[PendingOut])
async def admin_pending(
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    pending = list((await session.execute(
        select(PendingNotification).order_by(PendingNotification.created_at.desc())
    )).scalars().all())
    return [PendingOut(id=p.id, target_user_id=p.target_user_id, payload=p.payload, created_at=p.created_at.isoformat()) for p in pending]


@router.delete("/pending/{notification_id}", status_code=204)
async def admin_delete_pending(
    notification_id: int,
    actor_id: int = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    notif = (await session.execute(
        select(PendingNotification).where(PendingNotification.id == notification_id)
    )).scalar_one_or_none()
    if notif is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Not found")
    await session.delete(notif)
    await session.flush()
