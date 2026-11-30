"""Статистика и баланс (для своего раздела и для раздела «Жена»)."""

from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app import db
from app.handlers.money import money_line
from app.keyboards import BTN_STATS, periods_kb
from app.storage import DEFAULT_PROFILE, PROFILE_WIFE
from app.utils.money import format_money
from app.utils.timeutil import period_label, period_start

router = Router(name="stats")

PERIODS = ("day", "week", "month", "year", "all")


def _render_group(title: str, groups: list[dict], total: int) -> list[str]:
    """Строки раздела «по категориям»."""
    if not groups:
        return []

    lines = [title]
    denominator = total or 1
    for group in groups:
        share = group["total"] / denominator * 100
        lines.append(
            f"• {html.escape(group['category'])} — {format_money(group['total'])} ({share:.0f}%)"
        )
    lines.append("")
    return lines


async def render_stats(
    user_id: int,
    period: str,
    profile: str = DEFAULT_PROFILE,
) -> str:
    """Собирает текст отчёта за период для нужного раздела."""
    start = period_start(period)
    start_iso = start.isoformat() if start else None

    totals = await db.totals(user_id, start=start_iso, profile=profile)
    groups = await db.totals_by_category(user_id, start=start_iso, profile=profile)

    balance = totals["balance"]
    if balance > 0:
        balance_icon = "🟢"
    elif balance < 0:
        balance_icon = "🔴"
    else:
        balance_icon = "⚪️"

    if profile == DEFAULT_PROFILE:
        header = f"📊 <b>Итоги {period_label(period)}</b>"
    else:
        header = f"👩 <b>Жена — итоги {period_label(period)}</b>"

    lines = [
        header,
        "",
        f"⬆️ Доходы: <b>{format_money(totals['income'])}</b>",
        f"⬇️ Расходы: <b>{format_money(totals['expense'])}</b>",
        "────────────────",
        f"{balance_icon} Итог периода: <b>{format_money(balance)}</b>",
        await money_line(user_id, profile),
        "",
    ]

    lines += _render_group(
        "🔻 <b>Расходы по категориям</b>",
        [g for g in groups if g["type"] == "expense"],
        totals["expense"],
    )
    lines += _render_group(
        "🔺 <b>Доходы по категориям</b>",
        [g for g in groups if g["type"] == "income"],
        totals["income"],
    )

    if not groups:
        lines.append("За этот период операций пока нет.")

    return "\n".join(lines).strip()


@router.message(Command("stats"))
@router.message(F.text == BTN_STATS)
async def stats_today(message: Message) -> None:
    text = await render_stats(message.from_user.id, "day")
    await message.answer(text, reply_markup=periods_kb("day"))


@router.message(Command("balance"))
async def balance_all_time(message: Message) -> None:
    text = await render_stats(message.from_user.id, "all")
    await message.answer(text, reply_markup=periods_kb("all"))


@router.callback_query(F.data == "wife:stats")
async def wife_stats(call: CallbackQuery) -> None:
    await call.answer()
    text = await render_stats(call.from_user.id, "day", PROFILE_WIFE)
    await call.message.answer(text, reply_markup=periods_kb("day", prefix="wstats"))


@router.callback_query(F.data.startswith("stats:") | F.data.startswith("wstats:"))
async def switch_period(call: CallbackQuery) -> None:
    prefix, _, period = call.data.partition(":")
    if period not in PERIODS:
        await call.answer("Неизвестный период", show_alert=True)
        return

    profile = DEFAULT_PROFILE if prefix == "stats" else PROFILE_WIFE
    text = await render_stats(call.from_user.id, period, profile)
    keyboard_prefix = "stats" if profile == DEFAULT_PROFILE else "wstats"

    await call.answer()
    await call.message.edit_text(text, reply_markup=periods_kb(period, prefix=keyboard_prefix))
