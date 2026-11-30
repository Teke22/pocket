"""Клавиатуры бота."""

from __future__ import annotations

from typing import Any, Iterable

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder

from app.utils.money import format_money
from app.utils.timeutil import short_datetime

BTN_INCOME = "➕ Доход"
BTN_EXPENSE = "➖ Расход"
BTN_STATS = "📊 Статистика"
BTN_HISTORY = "📜 История"
BTN_MONEY = "💰 Деньги"
BTN_CATEGORIES = "🗂 Категории"
BTN_WIFE = "👩 Жена"
BTN_HELP = "ℹ️ Помощь"
BTN_CANCEL = "❌ Отмена"

PERIOD_BUTTONS: tuple[tuple[str, str], ...] = (
    ("day", "Сегодня"),
    ("week", "Неделя"),
    ("month", "Месяц"),
    ("year", "Год"),
    ("all", "Всё время"),
)


def main_menu() -> ReplyKeyboardMarkup:
    """Постоянное меню под полем ввода."""
    kb = ReplyKeyboardBuilder()
    kb.row(KeyboardButton(text=BTN_INCOME), KeyboardButton(text=BTN_EXPENSE))
    kb.row(KeyboardButton(text=BTN_STATS), KeyboardButton(text=BTN_HISTORY))
    kb.row(KeyboardButton(text=BTN_MONEY), KeyboardButton(text=BTN_CATEGORIES))
    kb.row(KeyboardButton(text=BTN_WIFE), KeyboardButton(text=BTN_HELP))
    return kb.as_markup(resize_keyboard=True, input_field_placeholder="Сумма и комментарий…")


def money_kb(wife: bool = False) -> InlineKeyboardMarkup:
    """Кнопка «указать, сколько денег сейчас»."""
    kb = InlineKeyboardBuilder()
    kb.button(
        text="✏️ Указать сумму",
        callback_data="money:set:wife" if wife else "money:set",
    )
    kb.adjust(1)
    return kb.as_markup()


def clear_confirm_kb() -> InlineKeyboardMarkup:
    """Подтверждение полной очистки данных (кнопка есть только у /clear)."""
    kb = InlineKeyboardBuilder()
    kb.button(text="🧨 Да, удалить всё", callback_data="clear:confirm")
    kb.button(text="◀️ Отмена", callback_data="clear:cancel")
    kb.adjust(1)
    return kb.as_markup()


def wife_section_kb() -> InlineKeyboardMarkup:
    """Панель раздела «Жена»."""
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Доход жены", callback_data="wife:add:income")
    kb.button(text="➖ Расход жены", callback_data="wife:add:expense")
    kb.button(text="💰 Деньги жены", callback_data="wife:money")
    kb.button(text="📊 Статистика", callback_data="wife:stats")
    kb.button(text="📜 История", callback_data="wife:history")
    kb.button(text="◀️ Закрыть", callback_data="wife:close")
    kb.adjust(2, 2, 1, 1)
    return kb.as_markup()


def cancel_kb() -> ReplyKeyboardMarkup:
    """Клавиатура с одной кнопкой отмены ввода."""
    kb = ReplyKeyboardBuilder()
    kb.row(KeyboardButton(text=BTN_CANCEL))
    return kb.as_markup(resize_keyboard=True)


def categories_inline(categories: Iterable[dict[str, Any]]) -> InlineKeyboardMarkup:
    """Список категорий для выбора при добавлении операции."""
    kb = InlineKeyboardBuilder()
    for category in categories:
        kb.button(text=category["name"], callback_data=f"add:cat:{category['id']}")
    kb.adjust(2)
    kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="add:cancel"))
    return kb.as_markup()


def comment_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="⏭ Пропустить", callback_data="add:skip"))
    kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="add:cancel"))
    return kb.as_markup()


def periods_kb(active: str = "day", prefix: str = "stats") -> InlineKeyboardMarkup:
    """Переключатель периода в статистике (``prefix`` — для раздела жены)."""
    kb = InlineKeyboardBuilder()
    for key, title in PERIOD_BUTTONS:
        label = f"• {title} •" if key == active else title
        kb.button(text=label, callback_data=f"{prefix}:{key}")
    kb.adjust(3)
    return kb.as_markup()


def history_kb(
    operations: Iterable[dict[str, Any]],
    prefix: str = "hist",
) -> InlineKeyboardMarkup:
    """Кнопки удаления для каждой операции в истории."""
    kb = InlineKeyboardBuilder()
    for op in operations:
        icon = "➕" if op["type"] == "income" else "➖"
        kb.button(
            text=f"❌ {short_datetime(op['created_at'])} · {icon} {format_money(op['amount'])}",
            callback_data=f"{prefix}:del:{op['id']}",
        )
    kb.adjust(1)
    return kb.as_markup()


def categories_root_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Доходы", callback_data="cat:list:income")
    kb.button(text="➖ Расходы", callback_data="cat:list:expense")
    kb.adjust(2)
    return kb.as_markup()


def categories_manage_kb(
    op_type: str,
    categories: Iterable[dict[str, Any]],
) -> InlineKeyboardMarkup:
    """Управление категориями выбранного типа."""
    kb = InlineKeyboardBuilder()
    for category in categories:
        kb.button(text=f"🗑 {category['name']}", callback_data=f"cat:del:{category['id']}")
    kb.adjust(2)

    kb.row(InlineKeyboardButton(text="➕ Добавить категорию", callback_data=f"cat:new:{op_type}"))

    other_type = "expense" if op_type == "income" else "income"
    other_title = "➖ Расходы" if other_type == "expense" else "➕ Доходы"
    kb.row(
        InlineKeyboardButton(text=other_title, callback_data=f"cat:list:{other_type}"),
        InlineKeyboardButton(text="◀️ Назад", callback_data="cat:root"),
    )
    return kb.as_markup()
