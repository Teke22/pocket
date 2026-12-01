"""Точка входа: запуск телеграм-бота «карманный бухгалтер».

Два режима:

* **webhook** — если задан ``WEBHOOK_BASE_URL`` и есть ``$PORT`` (хостинг).
  Telegram сам стучится на ``/tg/<secret>``, поэтому сообщение будит спящий
  инстанс Render;
* **polling** — локальная разработка (и хостинг без webhook).

HTTP-сервер также отдаёт ``/health``, ``/diag`` и ``/dbcheck``.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import sys

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramNetworkError, TelegramUnauthorizedError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ErrorEvent, Message

from app.access import AccessMiddleware
from app.bot import create_bot
from app.config import get_settings
from app.db import close as close_db
from app.db import init_db
from app.handlers import build_router
from app.state import (
    set_access,
    set_error,
    set_mode,
    set_polling,
    set_ready,
    set_username,
)
from app.storage import describe
from app.webserver import start_http_server

logger = logging.getLogger(__name__)

RETRY_DELAY = 60


def webhook_secret(token: str) -> str:
    """Секрет пути webhook — детерминированный и непредсказуемый."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:32]


async def on_error(event: ErrorEvent) -> None:
    """Логируем падения, чтобы бот не «молчал»."""
    logger.error("Ошибка при обработке апдейта", exc_info=event.exception)
    set_error(f"{type(event.exception).__name__}: {event.exception}")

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


async def run_bot(bot: Bot, dispatcher: Dispatcher, retry: bool = True) -> None:
    """Polling с перезапуском при сетевых/авторизационных сбоях.

    ``retry=False`` (локальный запуск) — при ошибке сразу выходим с понятным
    сообщением, чтобы не крутить бесконечные попытки в консоли.
    """
    while True:
        try:
            me = await bot.get_me()
            set_username(me.username)
            logger.info("Бот запущен (polling): @%s", me.username)

            # drop_pending_updates=False: сообщения, отправленные пока инстанс
            # спал, обработаются после пробуждения, а не потеряются.
            await bot.delete_webhook(drop_pending_updates=False)
            set_polling(True)
            set_ready(True)
            set_error(None)

            await dispatcher.start_polling(bot, handle_signals=False)
            set_polling(False)
            logger.warning("Polling остановлен штатно — выходим")
            return
        except TelegramUnauthorizedError as error:
            set_polling(False)
            set_error(
                "Токен не принят Telegram (Unauthorized). "
                "Проверьте BOT_TOKEN в переменных окружения сервиса."
            )
            logger.error("Токен не принят Telegram: %s", error)
            if not retry:
                raise RuntimeError("токен не принят Telegram (Unauthorized)") from error
            await asyncio.sleep(RETRY_DELAY)
        except TelegramNetworkError as error:
            set_polling(False)
            set_error(f"Нет связи с api.telegram.org: {error}")
            logger.error(
                "Нет связи с api.telegram.org (%s). Нужен VPN/прокси (PROXY_URL) "
                "или сеть недоступна. Повтор через %s с.",
                error,
                RETRY_DELAY,
            )
            if not retry:
                raise RuntimeError(f"нет связи с api.telegram.org ({error})") from error
            await asyncio.sleep(RETRY_DELAY)
        except asyncio.CancelledError:
            set_polling(False)
            raise
        except Exception as error:  # noqa: BLE001
            set_polling(False)
            set_error(f"{type(error).__name__}: {error}")
            logger.exception("Неожиданная ошибка в polling — повтор через %s с", RETRY_DELAY)
            if not retry:
                raise
            await asyncio.sleep(RETRY_DELAY)


async def warm_up_webhook(
    bot: Bot,
    dispatcher: Dispatcher,
    base_url: str,
    secret: str,
    ready: asyncio.Event,
) -> None:
    """База + getMe + setWebhook с повторами; по готовности поднимаем флаг."""
    while True:
        try:
            await init_db()
            logger.info("База данных: %s", describe())

            me = await bot.get_me()
            set_username(me.username)

            await bot.set_webhook(
                url=f"{base_url}/tg/{secret}",
                allowed_updates=dispatcher.resolve_used_update_types(),
                drop_pending_updates=False,
            )
            set_error(None)
            set_ready(True)
            ready.set()
            logger.info("Бот готов (webhook): @%s, %s/tg/<secret>", me.username, base_url)
            return
        except Exception as error:  # noqa: BLE001
            set_error(f"инициализация: {error}")
            logger.exception("Инициализация не удалась — повтор через 15 с")
            await asyncio.sleep(15)


async def keep_alive(url: str) -> None:
    """Пинг собственного /health: не даёт free-инстансу Render заснуть."""
    import aiohttp

    interval = max(120, int(os.getenv("KEEPALIVE_INTERVAL") or 600))
    await asyncio.sleep(120)
    logger.info("Keep-alive: %s каждые %s с", url, interval)

    async with aiohttp.ClientSession() as session:
        while True:
            try:
                async with session.get(url, timeout=30) as response:
                    logger.debug("keep-alive: %s", response.status)
            except Exception as error:  # noqa: BLE001
                logger.warning("keep-alive не удался: %s", error)
            await asyncio.sleep(interval)


async def run_webhook(
    bot: Bot,
    dispatcher: Dispatcher,
    base_url: str,
    secret: str,
    port: int,
) -> None:
    """Webhook-режим.

    Порт поднимаем **сразу** (чтобы платформа видела живой сервис и не держала
    запрос минутами), а базу и webhook доготовим в фоне. Пока не готово,
    Telegram получает 503 и повторяет доставку.
    """
    set_mode("webhook")
    set_polling(False)
    set_ready(False)

    ready = asyncio.Event()
    runner = await start_http_server(
        port,
        bot=bot,
        dispatcher=dispatcher,
        secret=secret,
        ready=ready,
    )
    asyncio.create_task(warm_up_webhook(bot, dispatcher, base_url, secret, ready))
    asyncio.create_task(keep_alive(f"{base_url}/health"))

    try:
        await asyncio.Event().wait()  # живём, пока процесс не остановят
    finally:
        await runner.cleanup()


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )

    settings = get_settings()

    bot = create_bot()
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.include_router(build_router())
    dispatcher.errors.register(on_error)

    # Ограничение доступа: если ALLOWED_USER_IDS/ALLOWED_USERNAMES не заданы,
    # бот открыт для всех.
    access = AccessMiddleware(settings.allowed_ids, settings.allowed_usernames)
    dispatcher.message.outer_middleware(access)
    dispatcher.callback_query.outer_middleware(access)
    set_access(settings.restricted, settings.allowed_ids, settings.allowed_usernames)

    if settings.restricted:
        logger.info(
            "Доступ ограничен: ids=%s usernames=%s",
            sorted(settings.allowed_ids),
            sorted(settings.allowed_usernames),
        )
    else:
        logger.warning(
            "Доступ ОТКРЫТ для всех: ALLOWED_USER_IDS/ALLOWED_USERNAMES не заданы"
        )

    if settings.proxy:
        logger.info("Использую прокси: %s", settings.proxy)

    # Render (web service) передаёт порт в $PORT и ждёт, что мы его слушаем.
    port_raw = (os.getenv("PORT") or "").strip()
    hosted = port_raw.isdigit()
    port = int(port_raw) if hosted else 0

    set_mode("webhook" if (hosted and settings.webhook_base) else "polling")

    web_runner = None
    try:
        if hosted and settings.webhook_base:
            await run_webhook(
                bot,
                dispatcher,
                settings.webhook_base,
                webhook_secret(settings.token),
                port,
            )
        else:
            # Polling: база нужна до старта, порт — только для health-check.
            await init_db()
            logger.info("База данных: %s", describe())
            if hosted:
                web_runner = await start_http_server(port)
                logger.warning("WEBHOOK_BASE_URL не задан — работаю через polling")
            await run_bot(bot, dispatcher, retry=hosted)
    finally:
        if web_runner is not None:
            await web_runner.cleanup()
        await close_db()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Бот остановлен.")
    except RuntimeError as error:
        print(f"Не удалось запустить бота: {error}")
        sys.exit(1)
