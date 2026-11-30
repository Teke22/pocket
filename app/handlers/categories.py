"""Управление категориями доходов и расходов."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app import db
from app.keyboards import (
    BTN_CANCEL,
    BTN_CATEGORIES,
    cancel_kb,
    categories_manage_kb,
    categories_root_kb,
    main_menu,
)

router = Router(name="categories")

CANCEL_WORDS = {BTN_CANCEL, "отмена", "/cancel"}
MAX_NAME_LENGTH = 40


class AddCategory(StatesGroup):
    name = State()


async def _render_list(user_id: int, op_type: str) -> tuple[str, object]:
    categories = await db.list_categories(user_id, op_type)
    title = "➕ <b>Категории доходов</b>" if op_type == "income" else "➖ <b>Категории расходов</b>"

    if categories:
        text = (
            f"{title}\n\n"
            "🗑 — удалить категорию (старые операции останутся).\n"
            "➕ — добавить свою категорию."
        )
    else:
        text = f"{title}\n\nСписок пуст — добавьте первую категорию."

    return text, categories_manage_kb(op_type, categories)


@router.message(Command("categories"))
@router.message(F.text == BTN_CATEGORIES)
async def categories_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "<b>Категории</b>\nЧто показать?",
        reply_markup=categories_root_kb(),
    )


@router.callback_query(F.data == "cat:root")
async def categories_root(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    await call.message.edit_text(
        "<b>Категории</b>\nЧто показать?",
        reply_markup=categories_root_kb(),
    )


@router.callback_query(F.data.startswith("cat:list:"))
async def categories_list(call: CallbackQuery) -> None:
    op_type = call.data.split(":")[2]
    if op_type not in {"income", "expense"}:
        await call.answer("Неизвестный тип", show_alert=True)
        return

    text, keyboard = await _render_list(call.from_user.id, op_type)
    await call.answer()
    await call.message.edit_text(text, reply_markup=keyboard)


@router.callback_query(F.data.startswith("cat:new:"))
async def categories_new(call: CallbackQuery, state: FSMContext) -> None:
    op_type = call.data.split(":")[2]
    if op_type not in {"income", "expense"}:
        await call.answer("Неизвестный тип", show_alert=True)
        return

    await state.clear()
    await state.set_state(AddCategory.name)
    await state.update_data(op_type=op_type)

    await call.answer()
    word = "дохода" if op_type == "income" else "расхода"
    await call.message.answer(
        f"Введите название новой категории {word} (до {MAX_NAME_LENGTH} символов).\n"
        "Можно с эмодзи: <code>🍕 Фастфуд</code>",
        reply_markup=cancel_kb(),
    )


@router.callback_query(F.data.startswith("cat:del:"))
async def categories_delete(call: CallbackQuery) -> None:
    try:
        category_id = int(call.data.split(":")[2])
    except (IndexError, ValueError):
        await call.answer("Не понял категорию", show_alert=True)
        return

    category = await db.get_category(call.from_user.id, category_id)
    if category is None:
        await call.answer("Категория не найдена", show_alert=True)
        return

    removed = await db.delete_category(call.from_user.id, category_id)
    text, keyboard = await _render_list(call.from_user.id, category["type"])
    await call.answer(f"Удалено: {removed}" if removed else "Не удалось удалить")
    await call.message.edit_text(text, reply_markup=keyboard)


@router.message(StateFilter(AddCategory), F.text.in_(CANCEL_WORDS))
async def cancel_add_category(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Добавление категории отменено.", reply_markup=main_menu())


@router.message(AddCategory.name, F.text)
async def categories_add_name(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    op_type = data.get("op_type", "expense")
    name = (message.text or "").strip()

    if not name:
        await message.answer("Название пустое, попробуйте ещё раз.")
        return
    if len(name) > MAX_NAME_LENGTH:
        await message.answer(f"Слишком длинно — максимум {MAX_NAME_LENGTH} символов.")
        return

    created = await db.add_category(message.from_user.id, op_type, name)
    await state.clear()

    text, keyboard = await _render_list(message.from_user.id, op_type)
    prefix = "Категория добавлена ✅\n\n" if created else "Такая категория уже есть.\n\n"
    await message.answer(prefix + text, reply_markup=keyboard)
