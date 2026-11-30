"""Добавление доходов и расходов (кнопками, из раздела «Жена» и строкой)."""

from __future__ import annotations

import html
import re

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app import db
from app.keyboards import (
    BTN_CANCEL,
    BTN_EXPENSE,
    BTN_INCOME,
    cancel_kb,
    categories_inline,
    comment_kb,
    main_menu,
)
from app.storage import DEFAULT_PROFILE, PROFILE_WIFE, PROFILES
from app.utils.money import format_money, parse_amount
from app.utils.timeutil import today_local, utc_now_iso

router = Router(name="add")

CANCEL_WORDS = {BTN_CANCEL, "отмена", "/cancel"}

_WORD_RE = re.compile(r"^(доход|приход|заработал|расход|трата|потратил)\s+(.+)$", re.IGNORECASE | re.DOTALL)
_SIGN_RE = re.compile(r"^([+-])\s*(\d+(?:[.,]\d{1,2})?)\s*(.*)$", re.DOTALL)

INCOME_WORDS = {"доход", "приход", "заработал"}


class AddOperation(StatesGroup):
    amount = State()
    category = State()
    comment = State()


# --------------------------------------------------------------------------- #
# Разбор быстрого ввода
# --------------------------------------------------------------------------- #


def parse_quick(text: str | None) -> tuple[str, int, str | None] | None:
    """Разбирает строку вида ``-350 обед`` / ``доход 3000 подработка``."""
    if not text:
        return None

    raw = text.strip()
    if not raw or raw.startswith("/"):
        return None

    word_match = _WORD_RE.match(raw)
    if word_match:
        word = word_match.group(1).lower()
        op_type = "income" if word in INCOME_WORDS else "expense"
        parts = word_match.group(2).strip().split(maxsplit=1)
        amount = parse_amount(parts[0]) if parts else None
        if amount is None:
            return None
        note = parts[1].strip()[:200] if len(parts) > 1 else None
        return op_type, amount, note or None

    sign_match = _SIGN_RE.match(raw)
    if sign_match:
        op_type = "income" if sign_match.group(1) == "+" else "expense"
        amount = parse_amount(sign_match.group(2))
        if amount is None:
            return None
        note = (sign_match.group(3) or "").strip()[:200]
        return op_type, amount, note or None

    return None


#: Подсказки для автоподбора категории при быстром вводе.
CATEGORY_HINTS: dict[str, tuple[str, ...]] = {
    "еда": ("еда", "еду", "продукт", "обед", "ужин", "завтрак", "кафе", "ресторан", "кофе", "пицца"),
    "жильё": ("аренда", "квартир", "жкх", "коммунал", "отоплен"),
    "транспорт": ("такси", "метро", "автобус", "бензин", "заправк", "проезд", "электричк"),
    "покупки": ("покупк", "одежд", "техник", "маркетплейс", "озон", "wildberries"),
    "здоровье": ("аптек", "лекарств", "врач", "клиник", "стоматолог", "анализ"),
    "развлечения": ("кино", "бар", "игр", "концерт", "подписк", "театр"),
    "связь и интернет": ("связь", "интернет", "мобильн", "симк", "тариф"),
    "путешествия": ("отель", "поездк", "авиа", "тур", "хостел"),
    "зарплата": ("зарплат", "аванс", "оклад"),
    "фриланс": ("фриланс", "заказ", "подработ", "проект"),
    "подарки": ("подар", "подарил"),
    "инвестиции": ("дивиденд", "акци", "инвест"),
    "проценты": ("процент", "вклад", "кешбэк", "кэшбэк"),
}


def _plain_name(category_name: str) -> str:
    """``🍔 Еда`` → ``еда``."""
    return category_name.split(" ", 1)[-1].strip().lower()


async def _guess_category(
    user_id: int,
    op_type: str,
    note: str | None,
) -> str:
    """Пытается подобрать категорию по тексту комментария."""
    categories = await db.list_categories(user_id, op_type)
    names = [category["name"] for category in categories]

    if not names:
        await db.ensure_default_categories(user_id)
        names = [category["name"] for category in await db.list_categories(user_id, op_type)]

    if note:
        lowered = note.lower()
        for name in names:
            plain = _plain_name(name)
            if plain and plain in lowered:
                return name
        for name in names:
            for hint in CATEGORY_HINTS.get(_plain_name(name), ()):
                if hint in lowered:
                    return name

    if db.FALLBACK_CATEGORY in names:
        return db.FALLBACK_CATEGORY
    return names[0] if names else db.FALLBACK_CATEGORY


# --------------------------------------------------------------------------- #
# Сохранение
# --------------------------------------------------------------------------- #


def profile_prefix(profile: str) -> str:
    """``👩 Жена · `` для чужого раздела, иначе пусто."""
    if profile == DEFAULT_PROFILE:
        return ""
    return f"{PROFILES.get(profile, profile)} · "


async def save_operation(
    user_id: int,
    op_type: str,
    amount: int,
    category: str,
    note: str | None,
    profile: str = DEFAULT_PROFILE,
) -> str:
    """Пишет операцию в базу и возвращает текст подтверждения."""
    day = today_local()
    await db.add_operation(
        user_id=user_id,
        op_type=op_type,
        amount=amount,
        category=category,
        note=note,
        created_at=utc_now_iso(),
        local_date=day.isoformat(),
        profile=profile,
    )

    day_iso = day.isoformat()
    totals = await db.totals(user_id, start=day_iso, end=day_iso, profile=profile)
    balance = await db.get_balance_state(user_id, profile=profile)
    icon = "➕" if op_type == "income" else "➖"
    title = "Доход" if op_type == "income" else "Расход"
    prefix = profile_prefix(profile)

    lines = [
        f"{prefix}{icon} <b>{title} записан:</b> {format_money(amount)} · {html.escape(category)}"
    ]
    if note:
        lines.append(f"💬 {html.escape(note)}")
    lines.append("")
    lines.append(
        f"{prefix}Сегодня: доходы {format_money(totals['income'])}, "
        f"расходы {format_money(totals['expense'])}"
    )
    lines.append(f"💰 Денег сейчас: <b>{format_money(balance['current'])}</b>")
    if balance["updated_at"] is None:
        lines.append("<i>Остаток ещё не задан — /money, чтобы указать, сколько денег у вас сейчас.</i>")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Пошаговый ввод
# --------------------------------------------------------------------------- #


async def start_flow(
    message: Message,
    state: FSMContext,
    op_type: str,
    profile: str = DEFAULT_PROFILE,
) -> None:
    """Запускает ввод суммы для выбранного раздела."""
    await state.clear()
    await db.ensure_default_categories(message.from_user.id)
    await state.set_state(AddOperation.amount)
    await state.update_data(op_type=op_type, profile=profile)

    word = "дохода" if op_type == "income" else "расхода"
    prefix = profile_prefix(profile)
    await message.answer(
        f"{prefix}Введите сумму {word} числом — например <code>1500</code> или <code>1500,50</code>.",
        reply_markup=cancel_kb(),
    )


@router.message(Command("income"))
@router.message(F.text == BTN_INCOME)
async def income_start(message: Message, state: FSMContext) -> None:
    await start_flow(message, state, "income")


@router.message(Command("expense"))
@router.message(F.text == BTN_EXPENSE)
async def expense_start(message: Message, state: FSMContext) -> None:
    await start_flow(message, state, "expense")


@router.callback_query(F.data.startswith("wife:add:"))
async def wife_add_start(call: CallbackQuery, state: FSMContext) -> None:
    op_type = call.data.split(":")[2]
    if op_type not in {"income", "expense"}:
        await call.answer("Неизвестный тип", show_alert=True)
        return

    await call.answer()
    try:
        await call.message.edit_reply_markup(reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
    await start_flow(call.message, state, op_type, PROFILE_WIFE)


@router.message(StateFilter(AddOperation), F.text.in_(CANCEL_WORDS))
async def cancel_flow(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Отменил, ничего не записал.", reply_markup=main_menu())


@router.callback_query(F.data == "add:cancel")
async def cancel_flow_callback(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.answer("Отменено")
    try:
        await call.message.edit_reply_markup(reply_markup=None)
    except Exception:  # noqa: BLE001 — сообщение могло быть удалено
        pass
    await call.message.answer("Отменил, ничего не записал.", reply_markup=main_menu())


@router.message(AddOperation.amount, F.text)
async def amount_entered(message: Message, state: FSMContext) -> None:
    amount = parse_amount(message.text)
    if amount is None:
        await message.answer(
            "Не понял сумму 🤔 Введите положительное число, например "
            "<code>850</code> или <code>1250,90</code>."
        )
        return

    data = await state.get_data()
    op_type = data.get("op_type", "expense")
    profile = data.get("profile", DEFAULT_PROFILE)
    await state.update_data(amount=amount)

    categories = await db.list_categories(message.from_user.id, op_type)
    if not categories:
        await db.ensure_default_categories(message.from_user.id)
        categories = await db.list_categories(message.from_user.id, op_type)

    await state.set_state(AddOperation.category)
    await message.answer(
        f"{profile_prefix(profile)}Сумма: <b>{format_money(amount)}</b>\nВыберите категорию:",
        reply_markup=categories_inline(categories),
    )


@router.callback_query(AddOperation.category, F.data.startswith("add:cat:"))
async def category_chosen(call: CallbackQuery, state: FSMContext) -> None:
    try:
        category_id = int(call.data.split(":")[2])
    except (IndexError, ValueError):
        await call.answer("Не понял категорию", show_alert=True)
        return

    category = await db.get_category(call.from_user.id, category_id)
    if category is None:
        await call.answer("Категория не найдена", show_alert=True)
        return

    data = await state.get_data()
    if category["type"] != data.get("op_type"):
        await call.answer("Эта категория для другого типа операции", show_alert=True)
        return

    profile = data.get("profile", DEFAULT_PROFILE)
    await state.update_data(category=category["name"])
    await state.set_state(AddOperation.comment)

    await call.answer()
    await call.message.edit_text(
        f"{profile_prefix(profile)}Сумма: <b>{format_money(int(data['amount']))}</b>\n"
        f"Категория: <b>{html.escape(category['name'])}</b>\n\n"
        "Напишите комментарий или нажмите «Пропустить».",
        reply_markup=comment_kb(),
    )


@router.message(AddOperation.comment, F.text)
async def comment_entered(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    note = (message.text or "").strip()[:200] or None
    await state.clear()

    text = await save_operation(
        user_id=message.from_user.id,
        op_type=data.get("op_type", "expense"),
        amount=int(data.get("amount", 0)),
        category=data.get("category", db.FALLBACK_CATEGORY),
        note=note,
        profile=data.get("profile", DEFAULT_PROFILE),
    )
    await message.answer(text, reply_markup=main_menu())


@router.callback_query(F.data == "add:skip", AddOperation.comment)
async def comment_skipped(call: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()

    text = await save_operation(
        user_id=call.from_user.id,
        op_type=data.get("op_type", "expense"),
        amount=int(data.get("amount", 0)),
        category=data.get("category", db.FALLBACK_CATEGORY),
        note=None,
        profile=data.get("profile", DEFAULT_PROFILE),
    )

    await call.answer("Записано")
    try:
        await call.message.edit_reply_markup(reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
    await call.message.answer(text, reply_markup=main_menu())


# --------------------------------------------------------------------------- #
# Быстрый ввод текстом (регистрируется последним)
# --------------------------------------------------------------------------- #


@router.message(StateFilter(None), F.text)
async def quick_entry(message: Message) -> None:
    parsed = parse_quick(message.text)
    if parsed is None:
        if (message.text or "").startswith("/"):
            await message.answer("Неизвестная команда. Список команд — /help", reply_markup=main_menu())
        else:
            await message.answer(
                "Не понял 🤔\n\n"
                "Записать операцию можно так:\n"
                "<code>-350 обед</code> — расход\n"
                "<code>+50000 зарплата</code> — доход\n\n"
                "Для расходов жены — раздел <b>👩 Жена</b>. Справка — /help",
                reply_markup=main_menu(),
            )
        return

    op_type, amount, note = parsed
    category = await _guess_category(message.from_user.id, op_type, note)
    text = await save_operation(message.from_user.id, op_type, amount, category, note)
    await message.answer(text, reply_markup=main_menu())
