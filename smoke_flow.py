"""Сквозной смоук-тест бота без сети и без реального Telegram-токена.

Поднимает настоящий Dispatcher с настоящими хендлерами, но подменяет
сетевую сессию. Прогоняет сценарии: /start, быстрый ввод, пошаговый ввод,
статистика, история, категории, экспорт.

Запуск:  .venv\\Scripts\\python smoke_flow.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except AttributeError:  # pragma: no cover
    pass

SMOKE_DB = Path("smoke.db")
for suffix in ("", "-wal", "-shm"):
    path = Path(str(SMOKE_DB) + suffix)
    if path.exists():
        path.unlink()

os.environ["DB_PATH"] = str(SMOKE_DB)
os.environ["BOT_TOKEN"] = "42:smoke-token"
os.environ["TIMEZONE"] = "Europe/Moscow"
# Тест офлайн: гасим DATABASE_URL из .env, чтобы работать на локальном SQLite.
os.environ["DATABASE_URL"] = ""

from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.enums import ParseMode  # noqa: E402
from aiogram.fsm.storage.memory import MemoryStorage  # noqa: E402
from aiogram.types import CallbackQuery, Chat, Message, Update, User  # noqa: E402

from app.db import get_balance_state, init_db, list_categories, list_operations, totals  # noqa: E402
from app.handlers import build_router  # noqa: E402
from app.handlers.add import save_operation  # noqa: E402
from app.keyboards import BTN_MONEY, BTN_WIFE  # noqa: E402
from app.storage import PROFILE_WIFE  # noqa: E402

BOT_ID = 42
CHAT_ID = 100500
BOT_TOKEN = "42:smoke-token"

USER = User(id=CHAT_ID, is_bot=False, first_name="Тест", username="smoke_user")
CHAT = Chat(id=CHAT_ID, type="private")

FAILED: list[str] = []


class FakeSession(BaseSession):
    """Сессия-заглушка: запоминает вызовы API и возвращает фейковые ответы."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[object] = []

    async def close(self) -> None:
        return None

    async def stream_content(self, *args, **kwargs):  # noqa: ANN002, ANN003
        yield b""

    async def make_request(self, bot, method, timeout=None):  # noqa: ANN001, ANN003
        self.calls.append(method)
        name = type(method).__name__

        if name == "GetMe":
            return User(id=BOT_ID, is_bot=True, first_name="SmokeBot", username="smoke_bot")

        if name in {
            "SendMessage",
            "SendDocument",
            "EditMessageText",
            "EditMessageCaption",
            "EditMessageReplyMarkup",
        }:
            message = Message(
                message_id=len(self.calls) + 1,
                date=datetime.now(timezone.utc),
                chat=CHAT,
            )
            return message.as_(bot)

        return True

    # helpers ------------------------------------------------------------- #

    def last_text(self) -> str:
        for method in reversed(self.calls):
            text = getattr(method, "text", None)
            if isinstance(text, str) and text:
                return text
        return ""

    def last_markup(self):
        for method in reversed(self.calls):
            markup = getattr(method, "reply_markup", None)
            if markup is not None:
                return markup
        return None

    def recent_texts(self, count: int = 3) -> str:
        """Тексты последних вызовов (SendMessage/EditMessageText) одной строкой."""
        texts: list[str] = []
        for method in reversed(self.calls):
            text = getattr(method, "text", None)
            if isinstance(text, str) and text:
                texts.append(text)
            if len(texts) >= count:
                break
        return "\n".join(texts)


def check(name: str, condition: bool, extra: str = "") -> None:
    if condition:
        print(f"  ok   {name}")
    else:
        FAILED.append(name)
        print(f"  FAIL {name} {extra}")


class Flow:
    """Помощник для подачи апдейтов в dispatcher."""

    def __init__(self, dispatcher: Dispatcher, bot: Bot, session: FakeSession) -> None:
        self.dispatcher = dispatcher
        self.bot = bot
        self.session = session
        self.counter = 0

    def _next_id(self) -> int:
        self.counter += 1
        return self.counter

    async def text(self, text: str) -> None:
        message = Message(
            message_id=self._next_id(),
            date=datetime.now(timezone.utc),
            chat=CHAT,
            from_user=USER,
            text=text,
        )
        await self.dispatcher.feed_update(
            self.bot, Update(update_id=self._next_id(), message=message)
        )

    async def callback(self, data: str, with_message: bool = False) -> None:
        source = Message(
            message_id=self._next_id(),
            date=datetime.now(timezone.utc),
            chat=CHAT,
            from_user=USER,
            text="заглушка",
        ).as_(self.bot)

        callback = CallbackQuery(
            id=f"cb-{self._next_id()}",
            from_user=USER,
            chat_instance="smoke",
            data=data,
            message=source if with_message else source,
        )
        await self.dispatcher.feed_update(
            self.bot, Update(update_id=self._next_id(), callback_query=callback)
        )


def find_callback_data(markup, prefix: str) -> str | None:
    if markup is None:
        return None
    for row in getattr(markup, "inline_keyboard", []) or []:
        for button in row:
            data = getattr(button, "callback_data", None)
            if data and data.startswith(prefix):
                return data
    return None


async def test_http_server(bot, dispatcher, session) -> None:
    """HTTP-порт: health-check, /diag и приём апдейтов через webhook."""
    import time as time_module

    import aiohttp

    from app.webserver import start_http_server

    port = 8099
    secret = "smoke-secret"
    runner = await start_http_server(port, bot=bot, dispatcher=dispatcher, secret=secret)
    try:
        async with aiohttp.ClientSession() as client:
            async with client.get(f"http://127.0.0.1:{port}/health") as response:
                payload = await response.json()
                check("health-check 200", response.status == 200, str(response.status))
                check("health-check тело", payload.get("status") == "ok", str(payload))

            async with client.get(f"http://127.0.0.1:{port}/diag") as response:
                diag = await response.json()
                check("diag 200", response.status == 200, str(response.status))
                check("diag содержит uptime", "uptime_seconds" in diag, str(diag))

            update = {
                "update_id": 990001,
                "message": {
                    "message_id": 99,
                    "date": int(time_module.time()),
                    "chat": {"id": CHAT_ID, "type": "private"},
                    "from": {
                        "id": CHAT_ID,
                        "is_bot": False,
                        "first_name": "Тест",
                        "username": "smoke_user",
                    },
                    "text": "/id",
                },
            }

            async with client.post(f"http://127.0.0.1:{port}/tg/{secret}", json=update) as response:
                check("webhook 200", response.status == 200, str(response.status))

            async with client.post(
                f"http://127.0.0.1:{port}/tg/wrong-secret", json=update
            ) as response:
                check("webhook 403 на чужой secret", response.status == 403, str(response.status))

        await asyncio.sleep(0.5)
        check(
            "webhook обработал апдейт",
            "Ваши данные в Telegram" in session.recent_texts(5),
            session.recent_texts(5)[:80],
        )
    finally:
        await runner.cleanup()


async def main() -> None:
    await init_db()

    session = FakeSession()
    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        session=session,
    )
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.include_router(build_router())
    flow = Flow(dispatcher, bot, session)

    print("\n[/start]")
    await flow.text("/start")
    check("приветствие", "Привет" in session.last_text(), session.last_text()[:80])

    await flow.text("/id")
    check("id: показан ID", str(CHAT_ID) in session.last_text(), session.last_text()[:80])
    check("id: показан username", "smoke_user" in session.last_text(), session.last_text()[:80])

    print("\n[быстрый ввод]")
    await flow.text("-350 обед")
    check("подтверждение расхода", "Расход записан" in session.last_text(), session.last_text()[:80])
    check("категория определилась", "🍔 Еда" in session.last_text())
    check("в подтверждении деньги", "Денег сейчас" in session.last_text(), session.last_text()[:120])
    check("подсказка про /money", "Остаток ещё не задан" in session.last_text(), session.last_text()[:120])

    await flow.text("+50000 зарплата")
    check("подтверждение дохода", "Доход записан" in session.last_text())
    check("категория дохода", "💼 Зарплата" in session.last_text())

    await flow.text("привет")
    check("непонятный текст → подсказка", "Не понял" in session.last_text())

    print("\n[пошаговый ввод: доход кнопкой]")
    await flow.text("➕ Доход")
    check("просит сумму", "Введите сумму" in session.last_text())

    await flow.text("1000")
    check("просит категорию", "Выберите категорию" in session.last_text())

    category_payload = find_callback_data(session.last_markup(), "add:cat:")
    check("есть кнопки категорий", category_payload is not None)

    await flow.callback(category_payload or "add:cat:1", with_message=True)
    check("просит комментарий", "комментарий" in session.last_text())

    await flow.callback("add:skip", with_message=True)
    check("доход записан после пропуска", "Доход записан" in session.last_text())

    print("\n[статистика]")
    await flow.text("📊 Статистика")
    stats_text = session.last_text()
    check("заголовок статистики", "Итоги" in stats_text, stats_text[:80])
    check("доходы в статистике", "51 000,00" in stats_text, stats_text[:120])
    check("итог периода в статистике", "Итог периода" in stats_text)
    check("деньги в статистике", "Денег сейчас" in stats_text)

    await flow.callback("stats:month")
    check("переключение периода", "за месяц" in session.last_text(), session.last_text()[:80])

    print("\n[история]")
    await flow.text("📜 История")
    history_text = session.last_text()
    check("история не пуста", "Последние операции" in history_text)
    delete_payload = find_callback_data(session.last_markup(), "hist:del:")
    check("есть кнопки удаления", delete_payload is not None)

    before = len(await list_operations(CHAT_ID, limit=50))
    await flow.callback(delete_payload or "hist:del:1")
    after = len(await list_operations(CHAT_ID, limit=50))
    check("удаление из истории", after == before - 1, f"{before} → {after}")

    print("\n[категории]")
    await flow.text("🗂 Категории")
    check("меню категорий", "Категории" in session.last_text(), session.last_text()[:80])

    await flow.callback("cat:list:expense")
    check("список категорий расходов", "Категории расходов" in session.last_text())

    await flow.callback("cat:new:expense")
    check("просит название", "название" in session.last_text())

    await flow.text("🍕 Фастфуд")
    check("категория добавлена", "добавлена" in session.last_text(), session.last_text()[:80])

    print("\n[/export]")
    calls_before = len(session.calls)
    await flow.text("/export")
    documents = [
        call for call in session.calls[calls_before:] if type(call).__name__ == "SendDocument"
    ]
    check("отправлен CSV", len(documents) == 1)

    print("\n[данные]")
    summary = await totals(CHAT_ID)
    check("итоговый доход", summary["income"] > 0, str(summary))
    check("итоговый расход", summary["expense"] == 35000, str(summary))
    check("у жены пока пусто", (await totals(CHAT_ID, profile=PROFILE_WIFE))["expense"] == 0)

    print("\n[раздел «Жена»]")
    await flow.text(BTN_WIFE)
    check("панель жены", "Раздел «Жена»" in session.last_text(), session.last_text()[:80])

    await flow.callback("wife:add:expense", with_message=True)
    check("жена: просит сумму", "Введите сумму" in session.last_text())

    await flow.text("500")
    check("жена: просит категорию", "Выберите категорию" in session.last_text())

    wife_category = find_callback_data(session.last_markup(), "add:cat:")
    await flow.callback(wife_category or "add:cat:1", with_message=True)
    await flow.callback("add:skip", with_message=True)
    check("жена: расход записан", "Расход записан" in session.recent_texts(), session.recent_texts()[:80])

    wife_totals = await totals(CHAT_ID, profile=PROFILE_WIFE)
    check("жена: сумма 500", wife_totals["expense"] == 50000, str(wife_totals))
    mine = await totals(CHAT_ID)
    check("мои суммы не изменились", mine["expense"] == 35000, str(mine))

    await flow.callback("wife:stats", with_message=True)
    check("жена: статистика", "Жена — итоги" in session.last_text(), session.last_text()[:80])

    await flow.callback("wstats:month", with_message=True)
    check("жена: переключение периода", "за месяц" in session.last_text(), session.last_text()[:80])

    await flow.callback("wife:history", with_message=True)
    check("жена: история", "Последние операции" in session.last_text())
    wife_delete = find_callback_data(session.last_markup(), "whist:del:")
    check("жена: кнопки удаления", wife_delete is not None)

    await flow.callback(wife_delete or "whist:del:1")
    check("жена: операция удалена", (await totals(CHAT_ID, profile=PROFILE_WIFE))["expense"] == 0)
    check("мои данные целы", (await totals(CHAT_ID))["expense"] == 35000)

    print("\n[деньги сейчас]")
    await flow.text(BTN_MONEY)
    check("панель денег", "Деньги сейчас" in session.last_text(), session.last_text()[:80])
    check("кнопка установки", find_callback_data(session.last_markup(), "money:set") is not None)

    await flow.callback("money:set", with_message=True)
    check("просит остаток", "сколько денег" in session.last_text(), session.last_text()[:80])

    await flow.text("45000")
    money_text = session.recent_texts(2)
    check("остаток 45 000", "45 000,00" in money_text, money_text[:120])
    check("в базе 45 000", (await get_balance_state(CHAT_ID))["current"] == 4500000)

    await flow.text("/money 50000")
    check("команда с суммой", "50 000,00" in session.recent_texts(2), session.recent_texts(2)[:120])
    check("в базе 50 000", (await get_balance_state(CHAT_ID))["current"] == 5000000)

    await flow.callback("wife:money", with_message=True)
    check("деньги жены", "Деньги жены" in session.last_text(), session.last_text()[:80])

    # Готовим по операции в каждом разделе для проверки полной очистки.
    await save_operation(CHAT_ID, "expense", 10000, "🍔 Еда", "жена-тест", profile=PROFILE_WIFE)

    print("\n[очистка данных (/clear)]")
    await flow.text("/clear")
    check("запрос подтверждения", "Полная очистка данных" in session.last_text(), session.last_text()[:80])
    check("есть кнопка отмены", find_callback_data(session.last_markup(), "clear:cancel") is not None)

    await flow.callback("clear:cancel", with_message=True)
    check("отмена очистки", "отменена" in session.last_text(), session.last_text()[:80])
    check("данные на месте", len(await list_operations(CHAT_ID, limit=50)) > 0)

    await flow.text("/clear")
    await flow.callback("clear:confirm", with_message=True)
    check("подтверждение очистки", "Данные очищены" in session.recent_texts(), session.recent_texts()[:80])
    check("мой раздел пуст", len(await list_operations(CHAT_ID, limit=50)) == 0)
    check(
        "раздел жены тоже пуст",
        len(await list_operations(CHAT_ID, limit=50, profile=PROFILE_WIFE)) == 0,
    )
    check("категории восстановлены", len(await list_categories(CHAT_ID, "expense")) > 0)
    check("остаток сброшен", (await get_balance_state(CHAT_ID))["current"] == 0)

    await flow.text("/clear")
    check("повторная очистка не нужна", "очищать нечего" in session.last_text(), session.last_text()[:80])

    await test_http_server(bot, dispatcher, session)
    await bot.session.close()

    print("\n" + "=" * 60)
    if FAILED:
        print(f"ПРОВАЛЕНО ПРОВЕРОК: {len(FAILED)}")
        for name in FAILED:
            print(f" - {name}")
        raise SystemExit(1)

    print("Смоук-тест пройден ✅")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(SMOKE_DB) + suffix)
            if path.exists():
                path.unlink()
