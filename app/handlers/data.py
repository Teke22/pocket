"""Управление данными: полная очистка по команде /clear.

Кнопки в меню нет специально — очистку нельзя нажать случайно, только ввести
команду вручную (о ней написано в /help).
"""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app import db
from app.keyboards import clear_confirm_kb, main_menu

router = Router(name="data")


@router.message(Command("clear"))
async def ask_clear(message: Message, state: FSMContext) -> None:
    await state.clear()

    operations = await db.count_operations(message.from_user.id)

    if operations == 0:
        await message.answer(
            "🧹 Данных пока нет — очищать нечего.\n\n"
            "Запишите первую операцию, например <code>-350 обед</code>.",
            reply_markup=main_menu(),
        )
        return

    await message.answer(
        "🧹 <b>Полная очистка данных</b>\n\n"
        f"Будет удалено операций: <b>{operations}</b> (разделы «Я» и «Жена»).\n"
        "Категории вернутся к стандартному набору.\n\n"
        "⚠️ Действие необратимо. Если история нужна — сначала выгрузите её командой /export.",
        reply_markup=clear_confirm_kb(),
    )


@router.callback_query(F.data == "clear:confirm")
async def do_clear(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()

    result = await db.clear_all(call.from_user.id)

    await call.answer("Готово")
    try:
        await call.message.edit_text(
            "✅ <b>Данные очищены</b>\n\n"
            f"Удалено операций: <b>{result['operations']}</b>.\n"
            "Категории сброшены к стандартным.",
            reply_markup=None,
        )
    except Exception:  # noqa: BLE001 — сообщение могли удалить
        pass

    await call.message.answer(
        "Можно начинать с чистого листа: <code>-350 обед</code>, "
        "<code>+50000 зарплата</code> или кнопки ➕ / ➖.",
        reply_markup=main_menu(),
    )


@router.callback_query(F.data == "clear:cancel")
async def cancel_clear(call: CallbackQuery) -> None:
    await call.answer("Отменено")
    try:
        await call.message.edit_text("Очистка отменена — данные на месте.", reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
