"""Онбординг, дисклеймер, согласие, главное меню."""
from __future__ import annotations

import json

from maxapi import F
from maxapi.context.base import BaseContext
from maxapi.dispatcher import Router
from maxapi.enums.parse_mode import ParseMode
from maxapi.filters.command import Command, CommandStart
from maxapi.types.attachments.buttons.callback_button import CallbackButton
from maxapi.types.attachments.buttons.open_app_button import OpenAppButton
from maxapi.types.updates.bot_started import BotStarted
from maxapi.types.updates.message_callback import MessageCallback
from maxapi.types.updates.message_created import MessageCreated
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder

from api.meta_service import diagnostics_payload
from api.registration_service import (
    RegistrationError,
    accept_documents,
    apply_teacher_invite,
    complete_teacher_invite,
    complete_registration,
    ensure_user_for_registration,
    registration_missing_step,
    save_full_name,
    save_phone,
    save_student_group,
)
from bot.instance import bot, dp
from maxapi.filters.contact import Contact as ContactFilter

from bot.keyboards import (
    back_to_menu_kb,
    consent_kb,
    decline_kb,
    docs_kb,
    full_name_back_kb,
    group_back_kb,
    info_kb,
    main_menu_kb,
    phone_request_kb,
)
from bot.states import Registration
from config import TEACHERS, settings
from db.engine import async_session_factory
from db.models import UserRole
from db.repo import (
    delete_pending_notification,
    get_or_create_user,
    get_pending_notifications,
    has_active_consent,
)

router = Router()
MD = ParseMode.MARKDOWN

INFO_TEXT = (
    "👋 **AskRTU** — сервис обращений к преподавателям.\n"
    "> Бот помогает студентам РТУ МИРЭА быстро получать консультации и ответы от преподавателей.\n"
    "\n"
    "**Возможности сервиса:**\n"
    "— отправка обращений конкретному преподавателю\n"
    "— контроль получения и обратной связи\n"
    "— прозрачный и удобный процесс взаимодействия\n\n"
    "⚠️ Разработано командой хакатона университета. "
    "Не является официальной функцией платформы Max."
)

CONSENT_TEXT = (
    "📁 Для работы сервиса мы сохраняем:\n"
    "— ваш числовой ID в Max\n"
    "— отображаемое имя, ФИО, телефон\n"
    "— тексты обращений и историю действий\n\n"
    f"Нажимая «Принимаю», вы принимаете Правила использования и Политику конфиденциальности."
)

PHONE_TEXT = (
    "💭 **AskRTU** — Регистрация: **Телефон**\n> Нажмите кнопку, чтобы поделиться номером."
)

FULL_NAME_TEXT = "💭 **AskRTU** — Регистрация: **ФИО**\n> Отправьте фамилию, имя и отчество одной строкой."

GROUP_TEXT = "💭 **AskRTU** — Регистрация: **Группа**\n> Отправьте номер учебной группы."

DECLINE_TEXT = (
    "Без согласия на обработку данных воспользоваться сервисом невозможно.\n\n"
    "Если передумаете — можно вернуться и принять условия."
)

MENU_TEXT = "💭 **AskRTU** — сервис обращений к преподавателям.\n> Главное меню. Выберите действие:"

ABOUT_TEXT = (
    "**AskRTU** — учебный проект команды хакатона университета.\n\n"
    "Сервис позволяет студентам создавать обращения к преподавателям в виде тикетов "
    "и отслеживать их статус.\n\n"
    "Разработчик: команда хакатона университета.\n"
    f"Версия согласия: {settings.DOCS_VERSION}\n\n"
    "Проект не является официальным сервисом платформы Max или университета.\n\n"
    f"Правила: {settings.TERMS_URL}\n"
    f"Обработка данных: {settings.PRIVACY_URL}"
)

HELP_TEXT = (
    "**Как пользоваться:**\n\n"
    "**Через чат (кнопки):**\n"
    "1. В главном меню выберите «Мои обращения» или «Создать обращение»\n"
    "2. Следите за статусом — уведомление придёт сюда, в чат\n\n"
    "**Через мини-приложение:**\n"
    "1. Нажмите «Открыть приложение»\n"
    "2. Выберите преподавателя, категорию, опишите вопрос\n\n"
    "По техническим вопросам обратитесь к администратору."
)


# ── Вспомогательные функции ─────────────────────────────────────────────────

def _determine_role(user_id: int) -> tuple[UserRole, bool]:
    """Returns (role, force_role). force_role=True — config overrides DB."""
    if user_id in settings.admin_ids:
        return UserRole.admin, True
    if user_id in settings.moderator_ids:
        return UserRole.moderator, True
    teacher_ids = {t.user_id for t in TEACHERS if t.user_id is not None}
    if user_id in teacher_ids:
        return UserRole.teacher, True
    return UserRole.student, False


async def _deliver_pending(user_id: int) -> None:
    async with async_session_factory() as session:
        async with session.begin():
            pending = await get_pending_notifications(session, user_id)

    for notif in pending:
        try:
            try:
                data = json.loads(notif.payload)
                text = data.get("text", notif.payload)
                ticket_id = data.get("ticket_id")
                include_rating = bool(data.get("include_rating"))
            except (json.JSONDecodeError, TypeError, AttributeError):
                text = notif.payload
                ticket_id = None
                include_rating = False

            if ticket_id:
                kb = InlineKeyboardBuilder()
                if include_rating:
                    kb.row(
                        CallbackButton(text="Полезно", payload=f"t:rate:{ticket_id}:helpful"),
                        CallbackButton(text="Не полезно", payload=f"t:rate:{ticket_id}:not_helpful"),
                    )
                kb.row(CallbackButton(text="Открыть тикет", payload=f"t:open:{ticket_id}"))
                kb.row(OpenAppButton(
                    text="В мини-приложении",
                    web_app=settings.BOT_USERNAME,
                    payload=f"ticket-{ticket_id}",
                ))
                await bot.send_message(
                    user_id=user_id,
                    text=text,
                    attachments=[kb.as_markup()],
                    parse_mode=MD,
                )
            else:
                await bot.send_message(user_id=user_id, text=text, parse_mode=MD)
        except Exception:
            pass
        async with async_session_factory() as session:
            async with session.begin():
                await delete_pending_notification(session, notif.id)


def _extract_invite_token(text: str | None) -> str | None:
    if not text:
        return None
    parts = text.strip().split(maxsplit=1)
    if len(parts) < 2:
        return None
    token = parts[1].strip()
    if token.startswith("invite_"):
        return token[len("invite_"):]
    return token or None


async def _continue_registration(send_fn, context: BaseContext, user) -> None:
    consented = bool(user.terms_accepted_at)
    step = registration_missing_step(user, consented)
    if step is None:
        await context.clear()
        await send_fn(
            text=MENU_TEXT,
            attachments=[main_menu_kb(role=user.role, is_admin=(user.role == UserRole.admin)).as_markup()],
            parse_mode=MD,
        )
        return
    if step == "consent":
        await send_fn(text=INFO_TEXT, attachments=[info_kb().as_markup()], parse_mode=MD)
        return
    if step == "phone":
        await context.set_state(Registration.enter_phone)
        await send_fn(text=PHONE_TEXT, attachments=[phone_request_kb().as_markup()], parse_mode=MD)
        return
    if step == "full_name":
        await context.set_state(Registration.enter_full_name)
        await send_fn(text=FULL_NAME_TEXT, attachments=[full_name_back_kb().as_markup()], parse_mode=MD)
        return
    if step == "group":
        await context.set_state(Registration.enter_group)
        await send_fn(text=GROUP_TEXT, attachments=[group_back_kb().as_markup()], parse_mode=MD)


async def _finish_registration(session, context: BaseContext, user) -> None:
    data = await context.get_data()
    invite_token = data.get("invite_token")
    if invite_token and user.role == UserRole.teacher:
        await complete_teacher_invite(session, invite_token, user.user_id)
    await complete_registration(session, user)
    await context.clear()


async def _show_entry(send_fn, user_id: int, display_name: str, context: BaseContext, start_text: str | None = None) -> None:
    role, force_role = _determine_role(user_id)
    display_name = display_name or str(user_id)
    await context.clear()
    async with async_session_factory() as session:
        async with session.begin():
            token = _extract_invite_token(start_text)
            if token:
                try:
                    user = await apply_teacher_invite(session, token, user_id, display_name)
                    await context.update_data(invite_token=token)
                except RegistrationError as exc:
                    await send_fn(text=f"Приглашение не принято: {exc.message}", attachments=[], parse_mode=MD)
                    user = await ensure_user_for_registration(session, user_id, display_name, role, force_role)
            else:
                user = await ensure_user_for_registration(session, user_id, display_name, role, force_role)
            consented = await has_active_consent(session, user_id, settings.DOCS_VERSION)
            if consented and not user.terms_accepted_at:
                await accept_documents(session, user)

    await _continue_registration(send_fn, context, user)


# ── Точки входа ─────────────────────────────────────────────────────────────

@router.bot_started()
async def on_bot_started(event: BotStarted, context: BaseContext) -> None:
    user = event.user
    await _deliver_pending(user.user_id)
    await _show_entry(
        lambda **kw: event.bot.send_message(chat_id=event.chat_id, **kw),
        user.user_id,
        user.full_name,
        context,
    )


@router.message_created(CommandStart())
async def on_start(event: MessageCreated, context: BaseContext) -> None:
    user = event.message.sender
    text = getattr(event.message.body, "text", "") if event.message.body else ""
    await _show_entry(event.message.answer, user.user_id, user.full_name, context, text)


# ── Онбординг: согласие ─────────────────────────────────────────────────────

@router.message_callback(F.callback.payload == "onboard:consent")
async def on_show_consent(event: MessageCallback, context: BaseContext) -> None:
    await event.answer()
    await event.message.edit(text=CONSENT_TEXT, attachments=[consent_kb().as_markup()], parse_mode=MD)


@router.message_callback(F.callback.payload == "consent:accept")
async def on_consent_accept(event: MessageCallback, context: BaseContext) -> None:
    user = event.callback.user
    role, force_role = _determine_role(user.user_id)
    display_name = user.full_name or str(user.user_id)
    async with async_session_factory() as session:
        async with session.begin():
            db_user = await ensure_user_for_registration(session, user.user_id, display_name, role, force_role)
            await accept_documents(session, db_user)
    await event.answer(notification="Согласие принято")
    await context.set_state(Registration.enter_phone)
    await event.message.edit(text=PHONE_TEXT, attachments=[phone_request_kb().as_markup()], parse_mode=MD)


@router.message_callback(F.callback.payload == "consent:decline")
async def on_consent_decline(event: MessageCallback, context: BaseContext) -> None:
    await event.answer()
    await event.message.edit(text=DECLINE_TEXT, attachments=[decline_kb().as_markup()], parse_mode=MD)


@router.message_callback(F.callback.payload == "reg:phone_back")
async def on_reg_phone_back(event: MessageCallback, context: BaseContext) -> None:
    await event.answer()
    await context.clear()
    await event.message.edit(text=CONSENT_TEXT, attachments=[consent_kb().as_markup()], parse_mode=MD)


@router.message_callback(F.callback.payload == "reg:back:to_phone")
async def on_reg_back_to_phone(event: MessageCallback, context: BaseContext) -> None:
    await context.set_state(Registration.enter_phone)
    await event.answer()
    await event.message.edit(text=PHONE_TEXT, attachments=[phone_request_kb().as_markup()], parse_mode=MD)


@router.message_callback(F.callback.payload == "reg:back:to_full_name")
async def on_reg_back_to_full_name(event: MessageCallback, context: BaseContext) -> None:
    await context.set_state(Registration.enter_full_name)
    await event.answer()
    await event.message.edit(text=FULL_NAME_TEXT, attachments=[full_name_back_kb().as_markup()], parse_mode=MD)


@router.message_created(Registration.enter_phone, ContactFilter())
async def on_registration_phone_contact(event: MessageCreated, context: BaseContext, contact) -> None:
    user_id = event.message.sender.user_id
    display_name = event.message.sender.full_name or str(user_id)
    phone_raw = None
    try:
        payload = contact.payload
        if payload and hasattr(payload, "vcf"):
            phone_raw = payload.vcf.phone
    except Exception:
        phone_raw = None

    if not phone_raw:
        await event.message.answer(
            PHONE_TEXT,
            attachments=[phone_request_kb().as_markup()],
            parse_mode=MD,
        )
        return

    async with async_session_factory() as session:
        async with session.begin():
            db_user = await get_or_create_user(session, user_id, display_name, UserRole.student, force_role=False)
            try:
                await save_phone(session, db_user, phone_raw)
            except RegistrationError as exc:
                await event.message.answer(
                    f"{exc.message}. Попробуйте ещё раз.",
                    attachments=[phone_request_kb().as_markup()],
                    parse_mode=MD,
                )
                return
            next_step = registration_missing_step(db_user, True)
            if next_step is None:
                try:
                    await _finish_registration(session, context, db_user)
                except RegistrationError as exc:
                    await event.message.answer(f"{exc.message}. Начните регистрацию заново через /start.", parse_mode=MD)
                    return
                role = db_user.role
            else:
                role = db_user.role
    if next_step == "full_name":
        await context.set_state(Registration.enter_full_name)
        await event.message.answer(FULL_NAME_TEXT, parse_mode=MD)
    elif next_step == "group":
        await context.set_state(Registration.enter_group)
        await event.message.answer(GROUP_TEXT, parse_mode=MD)
    else:
        await event.message.answer(
            text=MENU_TEXT,
            attachments=[main_menu_kb(role=role, is_admin=(role == UserRole.admin)).as_markup()],
            parse_mode=MD,
        )


@router.message_created(Registration.enter_full_name, F.message.body.text)
async def on_registration_full_name(event: MessageCreated, context: BaseContext) -> None:
    user_id = event.message.sender.user_id
    text = event.message.body.text.strip()
    display_name = event.message.sender.full_name or str(user_id)
    async with async_session_factory() as session:
        async with session.begin():
            db_user = await get_or_create_user(session, user_id, display_name, UserRole.student, force_role=False)
            try:
                await save_full_name(session, db_user, text)
            except RegistrationError as exc:
                await event.message.answer(f"{exc.message}. Попробуйте ещё раз.", parse_mode=MD)
                return
            next_step = registration_missing_step(db_user, True)
            if next_step is None:
                try:
                    await _finish_registration(session, context, db_user)
                except RegistrationError as exc:
                    await event.message.answer(f"{exc.message}. Начните регистрацию заново через /start.", parse_mode=MD)
                    return
                role = db_user.role
            else:
                role = db_user.role
    if next_step == "group":
        await context.set_state(Registration.enter_group)
        await event.message.answer(GROUP_TEXT, parse_mode=MD)
    else:
        await event.message.answer(
            text=MENU_TEXT,
            attachments=[main_menu_kb(role=role, is_admin=(role == UserRole.admin)).as_markup()],
            parse_mode=MD,
        )


@router.message_created(Registration.enter_group, F.message.body.text)
async def on_registration_group(event: MessageCreated, context: BaseContext) -> None:
    user_id = event.message.sender.user_id
    text = event.message.body.text.strip()
    display_name = event.message.sender.full_name or str(user_id)
    async with async_session_factory() as session:
        async with session.begin():
            db_user = await get_or_create_user(session, user_id, display_name, UserRole.student, force_role=False)
            try:
                await save_student_group(session, db_user, text)
                await _finish_registration(session, context, db_user)
            except RegistrationError as exc:
                await event.message.answer(f"{exc.message}. Попробуйте ещё раз.", parse_mode=MD)
                return
    await event.message.answer(
        text=MENU_TEXT,
        attachments=[main_menu_kb(role=db_user.role, is_admin=(db_user.role == UserRole.admin)).as_markup()],
        parse_mode=MD,
    )


# ── Главное меню ────────────────────────────────────────────────────────────

@router.message_callback(F.callback.payload == "menu:home")
async def on_menu_home(event: MessageCallback, context: BaseContext) -> None:
    user = event.callback.user
    role, force_role = _determine_role(user.user_id)
    display_name = user.full_name or str(user.user_id)
    async with async_session_factory() as session:
        async with session.begin():
            db_user = await get_or_create_user(session, user.user_id, display_name, role, force_role=force_role)
            actual_role = db_user.role
            missing_step = registration_missing_step(db_user, await has_active_consent(session, user.user_id, settings.DOCS_VERSION))
    await event.answer()
    if missing_step is not None:
        await _continue_registration(
            lambda **kw: event.message.edit(**kw),
            context,
            db_user,
        )
        return
    await event.message.edit(
        text=MENU_TEXT,
        attachments=[main_menu_kb(role=actual_role, is_admin=(actual_role == UserRole.admin)).as_markup()],
        parse_mode=MD,
    )


@router.message_callback(F.callback.payload == "menu:about")
async def on_menu_about(event: MessageCallback, context: BaseContext) -> None:
    await event.answer()
    await event.message.edit(text=ABOUT_TEXT, attachments=[docs_kb().as_markup()], parse_mode=MD)


@router.message_callback(F.callback.payload == "menu:help")
async def on_menu_help(event: MessageCallback, context: BaseContext) -> None:
    await event.answer()
    await event.message.edit(text=HELP_TEXT, attachments=[back_to_menu_kb().as_markup()], parse_mode=MD)


@router.message_callback(F.callback.payload == "menu:docs")
async def on_menu_docs(event: MessageCallback, context: BaseContext) -> None:
    text = (
        f"**Документы (версия {settings.DOCS_VERSION})**\n\n"
        "Ваше согласие зафиксировано с этой версией документов."
    )
    await event.answer()
    await event.message.edit(text=text, attachments=[docs_kb().as_markup()], parse_mode=MD)


@router.message_callback(F.callback.payload == "menu:diagnostics")
async def on_menu_diagnostics(event: MessageCallback, context: BaseContext) -> None:
    user = event.callback.user
    role, force_role = _determine_role(user.user_id)
    display_name = user.full_name or str(user.user_id)
    async with async_session_factory() as session:
        async with session.begin():
            db_user = await get_or_create_user(session, user.user_id, display_name, role, force_role=force_role)
            if db_user.role not in (UserRole.teacher, UserRole.moderator, UserRole.admin):
                await event.answer(notification="Нет доступа")
                return
            diag = await diagnostics_payload(session)
    lines = [
        "**Диагностика**",
        f"Время сервера UTC: {diag['server_time']}",
        "X-Max-Init-Data: валиден",
        f"Версия БД: {diag['db_revision'] or 'не определена'}",
        "",
        "**Тикеты по статусам:**",
    ]
    lines.extend(f"• {key}: {value}" for key, value in diag["ticket_counts"].items())
    await event.answer()
    await event.message.edit(text="\n".join(lines), attachments=[back_to_menu_kb().as_markup()], parse_mode=MD)


@router.message_created(Command('whoami'))
async def on_whoami(event: MessageCreated, context: BaseContext) -> None:
    user = event.message.sender
    await event.message.answer(
        f"Ваш Max user\\_id: `{user.user_id}`",
        parse_mode=MD,
    )


dp.include_routers(router)
