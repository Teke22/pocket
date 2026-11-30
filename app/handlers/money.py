"""«Сколько у меня денег сейчас» — остаток, который не является доходом/расходом."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app import db
from app.keyboards import (
    BTN_CANCEL,
    BTN_MONEY,
    cancel_kb,
    main_menu,
    money_kb,
)
from app.storage import DEFAULT_PROFILE, PROFILE_WIFE
from app.utils.money import format_money, parse_amount
from app.utils.timeutil import short_datetime

router = Router(name="money")

CANCEL_WORDS = {BTN_CANCEL, "отмена", "/cancel"}


class MoneyStates(StatesGroup):
    amount = State()


def money_title(profile: str) -> str:
    return "💰 <b>Деньги сейчас</b>" if profile == DEFAULT_PROFILE else "👩 <b>Деньги жены</b>"


async def render_money_panel(user_id: int, profile: str = DEFAULT_PROFILE) -> str:
    """Текст панели остатка."""
    balance = await db.get_balance_state(user_id, profile=profile)

    lines = [
        money_title(profile),
        "",
        f"Сейчас: <b>{format_money(balance['current'])}</b>",
        "",
        "Как считается:",
        f"остаток на старте {format_money(balance['opening'])} "
        f"+ доходы {format_money(balance['income'])} "
        f"− расходы {format_money(balance['expense'])}.",
    ]

    if balance["updated_at"]:
        lines.append(f"Обновлено: {short_datetime(str(balance['updated_at']))}")
    else:
        lines.append("Остаток ещё не задавался — он равен сумме всех операций.")

    return "\n".join(lines)


async def money_line(user_id: int, profile: str = DEFAULT_PROFILE) -> str:
    """Короткая строка для статистики."""
    balance = await db.get_balance_state(user_id, profile=profile)
    return f"💰 Денег сейчас: <b>{format_money(balance['current'])}</b>"


@router.message(Command("money"))
@router.message(F.text == BTN_MONEY)
async def show_money(message: Message, state: FSMContext) -> None:
    await state.clear()

    raw = (message.text or "").strip()
    parts = raw.split(maxsplit=1)

    # /money 45000 — сразу задаём остаток одной командой.
    if raw.lower().startswith("/money") and len(parts) == 2:
        amount = parse_amount(parts[1])
        if amount is None:
            await message.answer(
                "Не понял сумму 🤔 Пример: <code>/money 45000</code> или <code>/money 45 000,50</code>."
            )
            return

        await db.set_current_balance(message.from_user.id, amount)
        text = await render_money_panel(message.from_user.id)
        await message.answer(
            f"{text}\n\nДальше остаток будет сам меняться от ваших доходов и расходов.",
            reply_markup=main_menu(),
        )
        return

    await message.answer(
        await render_money_panel(message.from_user.id),
        reply_markup=money_kb(),
    )


@router.callback_query(F.data == "wife:money")
async def wife_money(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    await call.message.answer(
        await render_money_panel(call.from_user.id, PROFILE_WIFE),
        reply_markup=money_kb(wife=True),
    )


@router.callback_query(F.data.startswith("money:set"))
async def ask_amount(call: CallbackQuery, state: FSMContext) -> None:
    profile = PROFILE_WIFE if call.data.endswith(":wife") else DEFAULT_PROFILE

    await state.clear()
    await state.set_state(MoneyStates.amount)
    await state.update_data(profile=profile)

    await call.answer()
    word = "У вас" if profile == DEFAULT_PROFILE else "У жены"
    await call.message.answer(
        f"{word} сколько денег прямо сейчас? Введите сумму — например <code>45000</code> "
        "или <code>45 000,50</code>.\n\n"
        "Это не доход и не расход: просто текущий остаток, от которого дальше "
        "считаются изменения.",
        reply_markup=cancel_kb(),
    )


@router.message(StateFilter(MoneyStates), F.text.in_(CANCEL_WORDS))
async def cancel_set(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Отменил, остаток не менял.", reply_markup=main_menu())


@router.message(MoneyStates.amount, F.text)
async def amount_entered(message: Message, state: FSMContext) -> None:
    amount = parse_amount(message.text)
    if amount is None:
        await message.answer(
            "Не понял сумму 🤔 Введите положительное число, например <code>45000</code>."
        )
        return

    data = await state.get_data()
    profile = data.get("profile", DEFAULT_PROFILE)
    await state.clear()

    await db.set_current_balance(message.from_user.id, amount, profile=profile)
    text = await render_money_panel(message.from_user.id, profile)
    await message.answer(
        f"{text}\n\nДальше остаток будет сам меняться от доходов и расходов.",
        reply_markup=main_menu(),
    )
