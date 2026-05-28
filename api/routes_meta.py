from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import CurrentUser, current_user, get_session
from api.meta_service import about_payload, diagnostics_payload
from api.registration_service import registration_missing_step
from app_version import API_VERSION, SERVICE_NAME
from config import settings
from db.models import UserRole

router = APIRouter()


@router.get("/healthz")
async def healthz():
    return {
        "ok": True,
        "status": "ok",
        "api_version": API_VERSION,
        "service": SERVICE_NAME,
        "environment": settings.ENVIRONMENT,
        "server_time": datetime.utcnow().isoformat() + "Z",
    }


@router.get("/healtz")
async def healtz():
    return await healthz()


@router.get("/api/me")
async def me(cu: CurrentUser = Depends(current_user)):
    missing_step = registration_missing_step(cu.user, not cu.needs_consent)
    return {
        "user_id": cu.user_id,
        "display_name": cu.user.display_name,
        "full_name": cu.user.full_name,
        "phone": cu.user.phone,
        "student_group": cu.user.student_group,
        "is_active": cu.user.is_active,
        "role": cu.role.value,
        "needs_consent": cu.needs_consent,
        "registration_missing_step": missing_step,
        "registration_complete": missing_step is None,
        "docs_version": settings.DOCS_VERSION,
    }


@router.get("/api/about")
async def about():
    return about_payload()


@router.get("/api/diagnostics")
async def diagnostics(
    cu: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    cu.require_role(UserRole.teacher, UserRole.moderator, UserRole.admin)
    return await diagnostics_payload(session)
