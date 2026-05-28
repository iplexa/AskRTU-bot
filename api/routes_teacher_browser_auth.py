"""Browser-based login for teachers: phone → bot confirmation → session cookie."""
from __future__ import annotations

import logging
import secrets
import time
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_session
from bot.instance import bot
from bot.keyboards import browser_login_confirm_kb
from db.models import BrowserLoginRequest, BrowserSession, UserRole
from db.models import User
from db.repo import add_journal
from maxapi.enums.parse_mode import ParseMode

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/teacher-browser-auth", tags=["teacher-browser-auth"])

_LOGIN_EXPIRY_MINUTES = 10
_SESSION_EXPIRY_DAYS = 7
_RATE_LIMIT_MAX = 5
_RATE_LIMIT_WINDOW = 300  # 5 minutes

# Per-IP rate buckets: {ip: [monotonic_timestamps]}
_rate_buckets: dict[str, list[float]] = {}


def _check_rate_limit(ip: str) -> None:
    now = time.monotonic()
    bucket = [t for t in _rate_buckets.get(ip, []) if now - t < _RATE_LIMIT_WINDOW]
    if len(bucket) >= _RATE_LIMIT_MAX:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail="Слишком много попыток входа")
    bucket.append(now)
    _rate_buckets[ip] = bucket


def _normalize_phone(raw: str) -> str | None:
    digits = "".join(c for c in raw if c.isdigit())
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    if len(digits) == 10:
        digits = "7" + digits
    if len(digits) != 11 or not digits.startswith("7"):
        return None
    return "+" + digits


# Neutral message so we don't reveal whether a phone exists in DB
_NEUTRAL_MSG = "Если указанный номер зарегистрирован, преподаватель получит запрос в боте"


class StartLoginRequest(BaseModel):
    phone: str


class StartLoginResponse(BaseModel):
    token: str
    expires_at: str
    message: str


class StatusResponse(BaseModel):
    status: str  # pending | confirmed | declined | expired


@router.post("/start", response_model=StartLoginResponse)
async def start_browser_login(
    body: StartLoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> StartLoginResponse:
    ip = request.client.host if request.client else "unknown"
    _check_rate_limit(ip)

    phone = _normalize_phone(body.phone)
    expires_at = datetime.utcnow() + timedelta(minutes=_LOGIN_EXPIRY_MINUTES)

    if phone is None:
        await add_journal(session, actor_id=0, action="browser_login_invalid_phone", detail=f"ip={ip}")
        return StartLoginResponse(token="", expires_at=expires_at.isoformat(), message=_NEUTRAL_MSG)

    result = await session.execute(
        select(User).where(
            User.phone == phone,
            User.role == UserRole.teacher,
            User.is_active == True,  # noqa: E712
        )
    )
    teacher = result.scalar_one_or_none()

    if teacher is None:
        await add_journal(session, actor_id=0, action="browser_login_no_teacher", detail=f"ip={ip}")
        # Return a fake-looking response — don't reveal phone not found
        return StartLoginResponse(token="", expires_at=expires_at.isoformat(), message=_NEUTRAL_MSG)

    token = secrets.token_urlsafe(32)
    login_req = BrowserLoginRequest(
        token=token,
        teacher_user_id=teacher.user_id,
        expires_at=expires_at,
        ip_address=ip,
    )
    session.add(login_req)
    await add_journal(
        session,
        actor_id=teacher.user_id,
        action="browser_login_started",
        detail=f"ip={ip} token_prefix={token[:8]}",
    )
    await session.flush()

    try:
        await bot.send_message(
            user_id=teacher.user_id,
            text=(
                f"🔐 *Запрос входа в браузерный кабинет*\n\n"
                f"С IP-адреса `{ip}` поступил запрос входа в браузерный кабинет "
                f"под вашим аккаунтом.\n"
                f"Ссылка действительна {_LOGIN_EXPIRY_MINUTES} минут.\n\n"
                f"Если это не вы — нажмите «Отклонить»."
            ),
            attachments=[browser_login_confirm_kb(token).as_markup()],
            parse_mode=ParseMode.MARKDOWN,
        )
    except Exception:
        log.exception("Failed to send browser login request to teacher %s", teacher.user_id)

    return StartLoginResponse(token=token, expires_at=expires_at.isoformat(), message=_NEUTRAL_MSG)


@router.get("/status", response_model=StatusResponse)
async def check_login_status(
    token: str,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> StatusResponse:
    if not token:
        return StatusResponse(status="expired")

    result = await session.execute(
        select(BrowserLoginRequest).where(BrowserLoginRequest.token == token)
    )
    req = result.scalar_one_or_none()

    if req is None or req.expires_at < datetime.utcnow():
        return StatusResponse(status="expired")
    if req.declined_at is not None:
        return StatusResponse(status="declined")
    if req.confirmed_at is None:
        return StatusResponse(status="pending")

    # confirmed — create session on first poll after confirmation
    if req.used_at is not None:
        return StatusResponse(status="expired")  # already consumed

    session_token = secrets.token_urlsafe(48)
    session_expires = datetime.utcnow() + timedelta(days=_SESSION_EXPIRY_DAYS)
    browser_session = BrowserSession(
        session_token=session_token,
        teacher_user_id=req.teacher_user_id,
        expires_at=session_expires,
        ip_address=req.ip_address,
    )
    session.add(browser_session)
    req.used_at = datetime.utcnow()
    await add_journal(
        session,
        actor_id=req.teacher_user_id,
        action="browser_session_created",
        detail=f"token_prefix={token[:8]}",
    )
    await session.flush()

    response.set_cookie(
        key="teacher_session",
        value=session_token,
        httponly=True,
        samesite="lax",
        max_age=_SESSION_EXPIRY_DAYS * 86400,
        secure=True,
    )
    return StatusResponse(status="confirmed")


@router.post("/logout")
async def logout(
    response: Response,
    teacher_session: Optional[str] = Cookie(None),
    session: AsyncSession = Depends(get_session),
):
    if teacher_session:
        result = await session.execute(
            select(BrowserSession).where(BrowserSession.session_token == teacher_session)
        )
        bs = result.scalar_one_or_none()
        if bs and bs.revoked_at is None:
            bs.revoked_at = datetime.utcnow()
            await add_journal(session, actor_id=bs.teacher_user_id, action="browser_logout")
            await session.flush()
    response.delete_cookie("teacher_session")
    return {"ok": True}
