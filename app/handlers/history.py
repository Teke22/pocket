"""История операций (для своего раздела и для раздела «Жена»), удаление и экспорт."""

from __future__ import annotations

import html
import io

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from app import db
from app.keyboards import BTN_HISTORY, history_kb, main_menu
from app.storage import DEFAULT_PROFILE, PROFILE_WIFE, PROFILES
from app.utils.money import CURRENCY, format_money
from app.utils.timeutil import short_datetime, to_local, today_local

router = Router(name="history")

HISTORY_LIMIT = 10


def build_history_text(
    operations: list[dict],
    profile: str = DEFAULT_PROFILE,
) -> str:
    title = "📜 <b>Последние операции</b>"
    if profile != DEFAULT_PROFILE:
        title = f"👩 <b>Последние операции — {PROFILES.get(profile, profile)}</b>"

    if not operations:
        return (
            "📜 История пуста.\n\n"
            "Запишите операцию кнопками ➕ / ➖ или строкой вроде <code>-350 обед</code>."
        )

    lines = [title, ""]
    for op in operations:
        icon = "➕" if op["type"] == "income" else "➖"
        line = (
            f"{short_datetime(op['created_at'])} · {icon} "
            f"{format_money(op['amount'])} · {html.escape(op['category'])}"
        )
        if op["note"]:
            line += f"\n💬 {html.escape(op['note'])}"
        lines.append(line)

    lines.append("")
    lines.append("Нажмите ❌ под сообщением, чтобы удалить операцию.")
    return "\n".join(lines)


@router.message(Command("history"))
@router.message(F.text == BTN_HISTORY)
async def show_history(message: Message) -> None:
    operations = await db.list_operations(message.from_user.id, limit=HISTORY_LIMIT)
    await message.answer(
        build_history_text(operations),
        reply_markup=history_kb(operations) if operations else main_menu(),
    )


@router.callback_query(F.data == "wife:history")
async def wife_history(call: CallbackQuery) -> None:
    operations = await db.list_operations(
        call.from_user.id, limit=HISTORY_LIMIT, profile=PROFILE_WIFE
    )
    await call.answer()
    await call.message.answer(
        build_history_text(operations, PROFILE_WIFE),
        reply_markup=history_kb(operations, prefix="whist") if operations else None,
    )


@router.callback_query(F.data.startswith("hist:del:") | F.data.startswith("whist:del:"))
async def delete_operation(call: CallbackQuery) -> None:
    parts = call.data.split(":")
    try:
        op_id = int(parts[2])
    except (IndexError, ValueError):
        await call.answer("Не понял операцию", show_alert=True)
        return

    profile = DEFAULT_PROFILE if parts[0] == "hist" else PROFILE_WIFE
    prefix = "hist" if profile == DEFAULT_PROFILE else "whist"

    deleted = await db.delete_operation(call.from_user.id, op_id)
    if not deleted:
        await call.answer("Операция уже удалена", show_alert=True)
        return

    operations = await db.list_operations(
        call.from_user.id, limit=HISTORY_LIMIT, profile=profile
    )
    await call.answer("Удалено")
    await call.message.edit_text(
        build_history_text(operations, profile),
        reply_markup=history_kb(operations, prefix=prefix) if operations else None,
    )


@router.message(Command("export"))
async def export_csv(message: Message) -> None:
    operations = await db.all_operations(message.from_user.id)
    if not operations:
        await message.answer("Пока нет операций для выгрузки.", reply_markup=main_menu())
        return

    buffer = io.StringIO()
    buffer.write("дата;время;раздел;тип;сумма;валюта;категория;комментарий\n")
    for op in operations:
        moment = to_local(op["created_at"])
        day = moment.strftime("%d.%m.%Y")
        clock = moment.strftime("%H:%M")
        profile = PROFILES.get(op.get("profile") or DEFAULT_PROFILE, "Я")
        op_type = "доход" if op["type"] == "income" else "расход"
        amount = f"{op['amount'] / 100:.2f}".replace(".", ",")
        note = (op["note"] or "").replace(";", ",").replace("\n", " ")
        buffer.write(
            f"{day};{clock};{profile};{op_type};{amount};{CURRENCY};{op['category']};{note}\n"
        )

    payload = ("\ufeff" + buffer.getvalue()).encode("utf-8")
    document = BufferedInputFile(payload, filename=f"operations-{today_local().isoformat()}.csv")

    await message.answer_document(
        document,
        caption=f"Выгружено операций: {len(operations)}",
    )
