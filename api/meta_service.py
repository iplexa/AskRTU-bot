"""Shared metadata and diagnostics for chat and mini-app."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from db.models import Ticket, TicketStatus


ABOUT_PAYLOAD = {
    "title": "AskRTU",
    "developer": "Команда хакатона университета",
    "disclaimer": "Сервис не является официальной функцией платформы Max или университета.",
    "description": "Учебный сервис обращений к преподавателям в формате тикетов.",
}


def about_payload() -> dict:
    return {
        **ABOUT_PAYLOAD,
        "docs_version": settings.DOCS_VERSION,
        "terms_url": settings.TERMS_URL,
        "privacy_url": settings.PRIVACY_URL,
    }


async def diagnostics_payload(session: AsyncSession) -> dict:
    counts = {status.value: 0 for status in TicketStatus}
    result = await session.execute(select(Ticket.status, func.count()).group_by(Ticket.status))
    for ticket_status, count in result.all():
        counts[ticket_status.value] = count

    try:
        version_result = await session.execute(text("select version_num from alembic_version limit 1"))
        db_revision = version_result.scalar_one_or_none()
    except Exception:
        db_revision = None

    return {
        "server_time": datetime.utcnow().isoformat(),
        "init_data_valid": True,
        "db_revision": db_revision,
        "ticket_counts": counts,
    }
