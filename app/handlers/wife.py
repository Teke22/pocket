"""Раздел «Жена» — отдельный учёт доходов и расходов, не смешивается со своими."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app import db
from app.handlers.money import money_line
from app.keyboards import BTN_WIFE, main_menu, wife_section_kb
from app.storage import PROFILE_WIFE
from app.utils.money import format_money

router = Router(name="wife")


async def render_wife_panel(user_id: int) -> str:
    totals = await db.totals(user_id, profile=PROFILE_WIFE)
    count = await db.count_operations(user_id, PROFILE_WIFE)

    return (
        "👩 <b>Раздел «Жена»</b>\n\n"
        "Доходы и расходы жены считаются отдельно и не попадают в вашу статистику.\n\n"
        f"Операций: <b>{count}</b>\n"
        f"⬆️ Доходы: {format_money(totals['income'])}\n"
        f"⬇️ Расходы: {format_money(totals['expense'])}\n"
        f"⚖️ Баланс: <b>{format_money(totals['balance'])}</b>\n"
        f"{await money_line(user_id, PROFILE_WIFE)}"
    )


@router.message(Command("wife"))
@router.message(F.text == BTN_WIFE)
async def wife_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await db.ensure_default_categories(message.from_user.id)
    await message.answer(
        await render_wife_panel(message.from_user.id),
        reply_markup=wife_section_kb(),
    )


@router.callback_query(F.data == "wife:close")
async def wife_close(call: CallbackQuery) -> None:
    await call.answer()
    try:
        await call.message.edit_reply_markup(reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
    await call.message.answer("Раздел «Жена» закрыт. Ваши данные не тронуты.", reply_markup=main_menu())
