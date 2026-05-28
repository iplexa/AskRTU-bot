"""Bot handlers for browser login confirmation/decline."""
from __future__ import annotations

import logging
from datetime import datetime

from maxapi import F
from maxapi.context.base import BaseContext
from maxapi.dispatcher import Router
from maxapi.types.updates.message_callback import MessageCallback
from sqlalchemy import select

from bot.instance import dp
from db.engine import async_session_factory
from db.models import BrowserLoginRequest
from db.repo import add_journal

log = logging.getLogger(__name__)
router = Router()


@router.message_callback(F.callback.payload.startswith("browser_login:confirm:"))
async def on_browser_login_confirm(event: MessageCallback, context: BaseContext) -> None:
    token = event.callback.payload.split(":", 2)[2]
    async with async_session_factory() as db:
        async with db.begin():
            result = await db.execute(
                select(BrowserLoginRequest).where(BrowserLoginRequest.token == token)
            )
            req = result.scalar_one_or_none()
            if req is None:
                await event.answer(notification="Запрос не найден или устарел")
                return
            if req.expires_at < datetime.utcnow():
                await event.answer(notification="Запрос устарел")
                await event.message.edit(text="⌛ Запрос входа устарел.", attachments=[])
                return
            if req.declined_at or req.confirmed_at:
                await event.answer(notification="Запрос уже обработан")
                return
            req.confirmed_at = datetime.utcnow()
            await add_journal(
                db,
                actor_id=event.callback.user.user_id,
                action="browser_login_confirmed",
                detail=f"token_prefix={token[:8]}",
            )

    await event.answer(notification="Вход подтверждён")
    await event.message.edit(
        text="✅ Вход в браузерный кабинет подтверждён.\nТеперь вы можете работать в браузере.",
        attachments=[],
    )


@router.message_callback(F.callback.payload.startswith("browser_login:decline:"))
async def on_browser_login_decline(event: MessageCallback, context: BaseContext) -> None:
    token = event.callback.payload.split(":", 2)[2]
    async with async_session_factory() as db:
        async with db.begin():
            result = await db.execute(
                select(BrowserLoginRequest).where(BrowserLoginRequest.token == token)
            )
            req = result.scalar_one_or_none()
            if req is None:
                await event.answer(notification="Запрос не найден")
                return
            if req.confirmed_at or req.declined_at:
                await event.answer(notification="Запрос уже обработан")
                return
            req.declined_at = datetime.utcnow()
            await add_journal(
                db,
                actor_id=event.callback.user.user_id,
                action="browser_login_declined",
                detail=f"token_prefix={token[:8]}",
            )

    await event.answer(notification="Вход отклонён")
    await event.message.edit(
        text=(
            "❌ Запрос входа в браузерный кабинет отклонён.\n"
            "Если это были не вы — проверьте безопасность аккаунта."
        ),
        attachments=[],
    )


dp.include_routers(router)
