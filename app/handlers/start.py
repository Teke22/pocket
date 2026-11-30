"""Команды /start, /help и кнопка «Помощь»."""

from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from app import db
from app.keyboards import BTN_HELP, main_menu

router = Router(name="start")

HELP_TEXT = """<b>Что я умею</b>

Записываю доходы и расходы и считаю итоги за день, неделю, месяц, год и всё время.

<b>Кнопки меню</b>
➕ <b>Доход</b> — записать поступление
➖ <b>Расход</b> — записать трату
📊 <b>Статистика</b> — итоги по периодам и категориям
📜 <b>История</b> — последние 10 операций, любую можно удалить
💰 <b>Деньги</b> — сколько у вас есть сейчас (это не доход и не расход)
🗂 <b>Категории</b> — свои категории доходов и расходов
👩 <b>Жена</b> — отдельный раздел: доходы и расходы жены считаются
  отдельно и не смешиваются с вашими

<b>Быстрый ввод одной строкой</b>
<code>-350 обед</code> — расход 350
<code>+50000 зарплата</code> — доход 50 000
<code>расход 1200 такси</code> / <code>доход 3000 подработка</code>

<b>Команды</b>
/income — добавить доход
/expense — добавить расход
/stats — статистика за сегодня
/balance — баланс за всё время
/money — сколько денег сейчас; <code>/money 45000</code> — сразу задать остаток
/history — история операций
/wife — раздел «Жена» (её доходы и расходы отдельно)
/export — выгрузка всех операций в CSV (с колонкой «раздел»)
/id — показать ваш Telegram ID (для ограничения доступа к боту)
/cancel — отменить текущий ввод

<b>Служебное (только вручную)</b>
/clear — удалить ВСЕ операции (оба раздела) и сбросить категории.
Кнопки для этого нет специально — чтобы не нажать случайно.
Перед очисткой сделайте /export: файл придёт в чат и останется как бэкап.
"""


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await db.ensure_default_categories(message.from_user.id)

    name = html.escape(message.from_user.first_name or "друг")
    await message.answer(
        f"Привет, <b>{name}</b>! 👋\n\n"
        "Я карманный бухгалтер: записываю доходы и расходы и считаю итоги.\n\n"
        "Запишите первую операцию кнопками ниже или одной строкой:\n"
        "<code>-350 обед</code> — это расход 350 ₽.\n\n"
        "Все подсказки — кнопка <b>ℹ️ Помощь</b>.",
        reply_markup=main_menu(),
    )


@router.message(Command("help"))
@router.message(F.text == BTN_HELP)
async def cmd_help(message: Message) -> None:
    await message.answer(HELP_TEXT, reply_markup=main_menu())


@router.message(Command("id", "myid"))
async def cmd_id(message: Message) -> None:
    user = message.from_user
    username = f"@{user.username}" if user.username else "не задан"

    await message.answer(
        "🪪 <b>Ваши данные в Telegram</b>\n\n"
        f"ID: <code>{user.id}</code>\n"
        f"Username: {html.escape(username)}\n\n"
        "ID нужен, чтобы ограничить доступ к боту (переменная ALLOWED_USER_IDS "
        "на хостинге). Если список не задан — бот открыт для всех.",
        reply_markup=main_menu(),
    )
