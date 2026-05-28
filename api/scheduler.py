"""Async scheduler for deferred consultation closure."""
from __future__ import annotations

import logging
from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from db.engine import async_session_factory
from db.models import Consultation, ConsultationStatus, Ticket, TicketStatus
from api.ticket_service import TicketActionError, close_consultation_due_action

log = logging.getLogger(__name__)
scheduler = AsyncIOScheduler()


def _job_id(ticket_id: int) -> str:
    return f"consultation-close-{ticket_id}"


def schedule_consultation_close(ticket_id: int, slot: str) -> None:
    if not scheduler.running:
        return
    run_date = datetime.fromisoformat(slot)
    scheduler.add_job(
        close_consultation_job,
        "date",
        run_date=run_date,
        args=[ticket_id],
        id=_job_id(ticket_id),
        replace_existing=True,
        misfire_grace_time=None,
    )


async def close_consultation_job(ticket_id: int) -> None:
    async with async_session_factory() as session:
        async with session.begin():
            try:
                await close_consultation_due_action(session, ticket_id, actor_id=0)
            except TicketActionError as exc:
                log.info("Consultation close job skipped for ticket %s: %s", ticket_id, exc.message)


async def restore_consultation_jobs() -> None:
    async with async_session_factory() as session:
        result = await session.execute(
            select(Ticket, Consultation)
            .join(Consultation, Consultation.ticket_id == Ticket.id)
            .where(
                Ticket.status == TicketStatus.assigned,
                Consultation.status == ConsultationStatus.confirmed,
                Consultation.chosen_slot.is_not(None),
            )
        )
        rows = list(result.all())
    for ticket, consultation in rows:
        if consultation.chosen_slot:
            schedule_consultation_close(ticket.id, consultation.chosen_slot)


async def start_scheduler() -> None:
    if not scheduler.running:
        scheduler.start()
    await restore_consultation_jobs()


async def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
