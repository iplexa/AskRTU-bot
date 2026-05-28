"""Registration and teacher invite domain logic."""
from __future__ import annotations

import re
import secrets
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from db.models import TeacherInvite, User, UserRole
from db.repo import add_journal, get_or_create_user, has_active_consent, record_consent


class RegistrationError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D+", "", raw or "")
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    if len(digits) == 10:
        digits = "7" + digits
    if not (10 <= len(digits) <= 15):
        raise RegistrationError("Некорректный номер телефона", 422)
    return "+" + digits


def registration_missing_step(user: User, consented: bool) -> str | None:
    if not consented or not user.terms_accepted_at:
        return "consent"
    if not user.phone:
        return "phone"
    if not user.full_name:
        return "full_name"
    if user.role == UserRole.student and not user.student_group:
        return "group"
    return None


async def ensure_user_for_registration(
    session: AsyncSession,
    user_id: int,
    display_name: str,
    role: UserRole,
    force_role: bool,
) -> User:
    user = await get_or_create_user(session, user_id, display_name, role, force_role=force_role)
    user.max_id = user_id
    return user


async def accept_documents(session: AsyncSession, user: User) -> None:
    if not await has_active_consent(session, user.user_id, settings.DOCS_VERSION):
        await record_consent(session, user.user_id, settings.DOCS_VERSION)
    now = datetime.utcnow()
    user.terms_accepted_at = now
    user.terms_version = settings.DOCS_VERSION
    user.privacy_version = settings.DOCS_VERSION
    await session.flush()


async def save_phone(session: AsyncSession, user: User, raw_phone: str) -> str:
    phone = normalize_phone(raw_phone)
    user.phone = phone
    user.phone_confirmed_at = datetime.utcnow()
    await session.flush()
    return phone


async def save_full_name(session: AsyncSession, user: User, full_name: str) -> None:
    value = " ".join((full_name or "").split())
    if len(value) < 5:
        raise RegistrationError("Укажите ФИО полностью", 422)
    user.full_name = value
    user.display_name = value
    await session.flush()


async def save_student_group(session: AsyncSession, user: User, group_name: str) -> None:
    value = " ".join((group_name or "").split()).upper()
    if len(value) < 2 or len(value) > 64:
        raise RegistrationError("Некорректная группа", 422)
    user.student_group = value
    await session.flush()


async def complete_registration(session: AsyncSession, user: User) -> None:
    await add_journal(session, user.user_id, "registration_completed", f"role={user.role.value}")


async def create_teacher_invite(
    session: AsyncSession,
    admin_id: int,
    teacher_full_name: str,
    expires_at: datetime,
    target_max_id: int | None = None,
    comment: str | None = None,
) -> TeacherInvite:
    full_name = " ".join(teacher_full_name.split())
    if len(full_name) < 5:
        raise RegistrationError("Teacher full name required", 422)
    if expires_at <= datetime.utcnow():
        raise RegistrationError("Expiration must be in future", 422)
    invite = TeacherInvite(
        token=secrets.token_urlsafe(32),
        teacher_full_name=full_name,
        target_max_id=target_max_id,
        created_by_admin_id=admin_id,
        expires_at=expires_at,
        comment=comment.strip() if comment else None,
    )
    session.add(invite)
    await session.flush()
    await add_journal(session, admin_id, "teacher_invite_created", f"invite_id={invite.id}")
    return invite


async def get_teacher_invite(session: AsyncSession, token: str) -> TeacherInvite | None:
    result = await session.execute(select(TeacherInvite).where(TeacherInvite.token == token))
    return result.scalar_one_or_none()


def invite_status(invite: TeacherInvite) -> str:
    now = datetime.utcnow()
    if invite.revoked_at:
        return "revoked"
    if invite.used_at:
        return "used"
    if invite.expires_at <= now:
        return "expired"
    return "active"


async def apply_teacher_invite(
    session: AsyncSession,
    token: str,
    user_id: int,
    display_name: str,
) -> User:
    invite = await get_teacher_invite(session, token)
    if invite is None:
        raise RegistrationError("Приглашение не найдено", 404)
    status = invite_status(invite)
    if status != "active":
        raise RegistrationError("Приглашение недействительно", 409)
    if invite.target_max_id is not None and invite.target_max_id != user_id:
        raise RegistrationError("Приглашение выписано на другого пользователя", 403)

    user = await get_or_create_user(session, user_id, display_name, UserRole.teacher, force_role=False)
    old_role = user.role
    user.role = UserRole.teacher
    user.max_id = user_id
    user.full_name = invite.teacher_full_name
    user.display_name = invite.teacher_full_name
    user.student_group = None
    # Assign a synthetic dir_id so the teacher appears in the student's teacher list.
    # If the admin later links this user to a static entry via /api/admin/teachers/.../link-user,
    # teacher_dir_id will be overwritten to the static dir_id (e.g. "t001").
    if not user.teacher_dir_id:
        user.teacher_dir_id = str(user_id)
    await session.flush()

    await add_journal(session, user_id, "max_id_bound", f"max_id={user_id}")
    if old_role != UserRole.teacher:
        await add_journal(session, user_id, "role_changed", f"{old_role.value} -> teacher")
    return user


async def complete_teacher_invite(session: AsyncSession, token: str, user_id: int) -> TeacherInvite:
    invite = await get_teacher_invite(session, token)
    if invite is None:
        raise RegistrationError("Приглашение не найдено", 404)
    status = invite_status(invite)
    if status != "active":
        if invite.used_by_user_id == user_id:
            return invite
        raise RegistrationError("Приглашение недействительно", 409)
    invite.used_at = datetime.utcnow()
    invite.used_by_user_id = user_id
    await session.flush()
    await add_journal(session, user_id, "teacher_invite_used", f"invite_id={invite.id}")
    return invite


async def revoke_teacher_invite(session: AsyncSession, invite_id: int, admin_id: int) -> TeacherInvite:
    invite = await session.get(TeacherInvite, invite_id)
    if invite is None:
        raise RegistrationError("Invite not found", 404)
    if not invite.revoked_at and not invite.used_at:
        invite.revoked_at = datetime.utcnow()
        await session.flush()
        await add_journal(session, admin_id, "teacher_invite_revoked", f"invite_id={invite.id}")
    return invite
