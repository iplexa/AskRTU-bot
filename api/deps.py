"""FastAPI зависимости: текущий пользователь из X-Max-Init-Data или browser session cookie."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import TEACHERS, settings
from db.engine import async_session_factory
from db.models import BrowserSession, User, UserRole
from db.repo import get_or_create_user, has_active_consent
from security import WebAppUser, validate_init_data


async def get_session():
    async with async_session_factory() as session:
        async with session.begin():
            yield session


def _determine_role(user_id: int) -> tuple[UserRole, bool]:
    """Returns (role, force_role). force_role=True means config overrides DB."""
    if user_id in settings.admin_ids:
        return UserRole.admin, True
    if user_id in settings.moderator_ids:
        return UserRole.moderator, True
    teacher_ids = {t.user_id for t in TEACHERS if t.user_id is not None}
    if user_id in teacher_ids:
        return UserRole.teacher, True
    return UserRole.student, False  # not in config — keep DB role


class CurrentUser:
    def __init__(self, user: User, webapp_user: WebAppUser | None, needs_consent: bool):
        self.user = user
        self.webapp_user = webapp_user
        self.needs_consent = needs_consent

    @property
    def user_id(self) -> int:
        return self.user.user_id

    @property
    def role(self) -> UserRole:
        return self.user.role

    def require_role(self, *roles: UserRole) -> None:
        if self.user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Forbidden")


async def _current_user_from_browser_session(
    session_token: str, db: AsyncSession
) -> CurrentUser:
    result = await db.execute(
        select(BrowserSession).where(
            BrowserSession.session_token == session_token,
            BrowserSession.revoked_at.is_(None),
            BrowserSession.expires_at > datetime.utcnow(),
        )
    )
    browser_session = result.scalar_one_or_none()
    if browser_session is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Session expired or invalid")

    user = await db.get(User, browser_session.teacher_user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    if user.role not in (UserRole.teacher, UserRole.admin, UserRole.moderator):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Browser login not allowed for this role")

    browser_session.last_used_at = datetime.utcnow()
    return CurrentUser(user=user, webapp_user=None, needs_consent=False)


async def current_user(
    request: Request,
    x_max_init_data: Optional[str] = Header(None, alias="X-Max-Init-Data"),
    session: AsyncSession = Depends(get_session),
) -> CurrentUser:
    # Cookie-based auth for browser teacher cabinet (only when no init data header)
    if not x_max_init_data:
        session_token = request.cookies.get("teacher_session")
        if session_token:
            return await _current_user_from_browser_session(session_token, session)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    webapp_user = validate_init_data(x_max_init_data)
    role, force_role = _determine_role(webapp_user.user_id)
    user = await get_or_create_user(
        session,
        user_id=webapp_user.user_id,
        display_name=webapp_user.display_name,
        role=role,
        force_role=force_role,
    )
    needs_consent = not await has_active_consent(session, user.user_id, settings.DOCS_VERSION)
    return CurrentUser(user=user, webapp_user=webapp_user, needs_consent=needs_consent)
