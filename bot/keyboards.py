from maxapi.types.attachments.buttons.callback_button import CallbackButton
from maxapi.types.attachments.buttons.link_button import LinkButton
from maxapi.types.attachments.buttons.open_app_button import OpenAppButton
from maxapi.types.attachments.buttons.request_contact import RequestContactButton
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder

from config import settings
from db.models import UserRole
from presentation.screens import ticket_actions, ticket_list_item


# ── Onboarding keyboards ──────────────────────────────────────────────────────

def info_kb() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="Продолжить →", payload="onboard:consent"))
    return kb


def phone_request_kb() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(RequestContactButton(text="📱 Поделиться номером телефона"))
    kb.row(CallbackButton(text="← Назад", payload="reg:phone_back"))
    return kb


def consent_kb() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="✅ Принимаю", payload="consent:accept"))
    kb.row(CallbackButton(text="❌ Не принимаю", payload="consent:decline"))
    kb.row(LinkButton(text="Правила использования", url=settings.TERMS_URL))
    kb.row(LinkButton(text="Политика конфиденциальности", url=settings.PRIVACY_URL))
    return kb


def full_name_back_kb() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="← Назад", payload="reg:back:to_phone"))
    return kb


def group_back_kb() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="← Назад", payload="reg:back:to_full_name"))
    return kb


def decline_kb() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="Пересмотреть решение", payload="onboard:consent"))
    return kb


def main_menu_kb(role: UserRole = UserRole.student, is_admin: bool = False) -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(OpenAppButton(text="🔄 Продолжить в приложении", web_app=settings.BOT_USERNAME, payload="menu"))
    if is_admin:
        kb.row(OpenAppButton(text="Панель администратора", web_app=settings.BOT_USERNAME, payload="admin-panel"))

    if role == UserRole.student:
        kb.row(CallbackButton(text="📨 Мои обращения", payload="t:list:mine:0"))
        kb.row(CallbackButton(text="✉️ Создать обращение", payload="t:create"))
    elif role == UserRole.teacher:
        kb.row(
            CallbackButton(text="📥 Очередь", payload="t:list:queue:0"),
            CallbackButton(text="🔄 Активные", payload="t:list:active:0"),
        )
        kb.row(CallbackButton(text="✅ Закрытые", payload="t:list:closed:0"))
    elif role == UserRole.moderator:
        kb.row(CallbackButton(text="🔄 Переназначение", payload="m:list:0"))

    kb.row(
        CallbackButton(text="Помощь", payload="menu:help"),
        CallbackButton(text="О сервисе", payload="menu:about"),
    )
    if role in (UserRole.teacher, UserRole.moderator, UserRole.admin):
        kb.row(CallbackButton(text="Диагностика", payload="menu:diagnostics"))
    kb.row(CallbackButton(text="Удалить мои данные", payload="account:delete"))
    return kb


def browser_login_confirm_kb(token: str) -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(
        CallbackButton(text="✅ Подтвердить вход", payload=f"browser_login:confirm:{token}"),
        CallbackButton(text="❌ Отклонить", payload=f"browser_login:decline:{token}"),
    )
    return kb


def back_to_menu_kb() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text="← Назад", payload="menu:home"), CallbackButton(text="🏠 Меню", payload="menu:home"))
    return kb


def docs_kb() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(LinkButton(text="Правила использования", url=settings.TERMS_URL))
    kb.row(LinkButton(text="Политика конфиденциальности", url=settings.PRIVACY_URL))
    kb.row(CallbackButton(text="← Назад", payload="menu:home"), CallbackButton(text="🏠 Меню", payload="menu:home"))
    return kb


# ── Ticket screen keyboards (shared: bot handlers + handoff endpoint) ─────────

def build_card_kb(ticket, role: UserRole, rating: str | None = None) -> InlineKeyboardBuilder:
    """Keyboard for a ticket card screen. Includes action buttons + OpenAppButton."""
    kb = InlineKeyboardBuilder()
    for action in ticket_actions(ticket.status, role):
        if action.id == "rate_helpful":
            payload = f"t:rate:{ticket.id}:helpful"
            label = ("✅ " if rating == "helpful" else "") + action.label
        elif action.id == "rate_not_helpful":
            payload = f"t:rate:{ticket.id}:not_helpful"
            label = ("✅ " if rating == "not_helpful" else "") + action.label
        elif action.id == "consultation_close_now":
            payload = f"t:cclose:{ticket.id}"
            label = action.label
        else:
            payload = f"t:{action.id}:{ticket.id}"
            label = action.label
        kb.row(CallbackButton(text=label, payload=payload))
    kb.row(CallbackButton(text="💬 Чат", payload=f"t:chat:{ticket.id}"))
    kb.row(OpenAppButton(
        text="🔄 Продолжить в приложении",
        web_app=settings.BOT_USERNAME,
        payload=f"ticket-{ticket.id}",
    ))
    list_type = "queue" if role == UserRole.teacher else "mine"
    kb.row(
        CallbackButton(text="◀ Список", payload=f"t:list:{list_type}:0"),
        CallbackButton(text="🏠 Меню", payload="menu:home"),
    )
    return kb


def build_list_kb(
    items_on_page: list,
    page: int,
    total_pages: int,
    list_type: str,
    role: UserRole,
) -> InlineKeyboardBuilder:
    """Keyboard for a ticket list screen. Includes tab bar, tickets, pagination, OpenAppButton."""
    kb = InlineKeyboardBuilder()
    if role == UserRole.teacher:
        kb.row(
            CallbackButton(text="📥 Очередь", payload="t:list:queue:0"),
            CallbackButton(text="🔄 Активные", payload="t:list:active:0"),
            CallbackButton(text="✅ Закрытые", payload="t:list:closed:0"),
        )
    for ticket in items_on_page:
        kb.row(CallbackButton(text=ticket_list_item(ticket), payload=f"t:open:{ticket.id}"))
    nav = []
    if page > 0:
        nav.append(CallbackButton(text="◀", payload=f"t:list:{list_type}:{page - 1}"))
    if total_pages > 1:
        nav.append(CallbackButton(text=f"{page + 1}/{total_pages}", payload="nav:noop"))
    if page < total_pages - 1:
        nav.append(CallbackButton(text="▶", payload=f"t:list:{list_type}:{page + 1}"))
    if nav:
        kb.row(*nav)
    kb.row(OpenAppButton(
        text="🔄 Продолжить в приложении",
        web_app=settings.BOT_USERNAME,
        payload=f"list-{list_type}",
    ))
    kb.row(CallbackButton(text="🏠 Меню", payload="menu:home"))
    return kb
