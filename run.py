"""Точка входа: запуск телеграм-бота «карманный бухгалтер».

Локально запускается как обычный polling-процесс. На хостинге (Render web
service) дополнительно поднимает HTTP-порт из $PORT для health-check, чтобы
платформа не считала сервис упавшим.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys

from aiogram import Dispatcher
from aiogram.exceptions import TelegramNetworkError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ErrorEvent, Message

from app.bot import create_bot
from app.config import get_settings
from app.db import DB_PATH, init_db
from app.handlers import build_router
from app.webserver import start_health_server

logger = logging.getLogger(__name__)


async def on_error(event: ErrorEvent) -> None:
    """Логируем падения, чтобы бот не «молчал»."""
    logger.error("Ошибка при обработке апдейта", exc_info=event.exception)

    update = event.update
    message: Message | None = update.message or (
        update.callback_query.message if update.callback_query else None
    )
    if isinstance(message, Message):
        try:
            await message.answer(
                "Упс, что-то пошло не так 😔 Попробуйте ещё раз или отправьте /start."
            )
        except Exception:  # noqa: BLE001 — сообщение могло быть недоступно
            pass


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )

    settings = get_settings()
    await init_db()
    logger.info("База данных: %s", DB_PATH)

    bot = create_bot()
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.include_router(build_router())
    dispatcher.errors.register(on_error)

    if settings.proxy:
        logger.info("Использую прокси: %s", settings.proxy)

    # Render (web service) передаёт порт в $PORT и ждёт, что мы его слушаем.
    web_runner = None
    port = (os.getenv("PORT") or "").strip()
    if port.isdigit():
        web_runner = await start_health_server(int(port))

    try:
        me = await bot.get_me()
        logger.info("Бот запущен: @%s", me.username)

        await bot.delete_webhook(drop_pending_updates=True)
        await dispatcher.start_polling(bot)
    except TelegramNetworkError as error:
        logger.error(
            "Нет связи с api.telegram.org (%s).\n"
            "Похоже, доступ к Telegram заблокирован или нет интернета.\n"
            "Включите VPN либо задайте прокси в .env, например:\n"
            "  PROXY_URL=socks5://user:pass@host:1080",
            error,
        )
        sys.exit(1)
    finally:
        if web_runner is not None:
            await web_runner.cleanup()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Бот остановлен.")
    except RuntimeError as error:
        print(f"Не удалось запустить бота: {error}")
        sys.exit(1)
