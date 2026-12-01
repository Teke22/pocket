"""HTTP-сервер для хостинга (Render): health-check, диагностика и webhook.

Эндпоинты:

* ``/health``  — всегда 200, если процесс жив (это дёргает Render);
* ``/diag``    — состояние бота: username, режим, polling, последняя ошибка;
* ``/dbcheck`` — реальный запрос к базе: бэкенд, версия, количество операций;
  ``?write=1`` дополнительно проверяет запись (операции и остаток);
* ``/tg/<secret>`` — приём апдейтов Telegram (webhook-режим).

Webhook важен для бесплатного плана Render: инстанс засыпает без входящих
HTTP-запросов, а сообщение в Telegram при polling его не будит. При webhook
каждое сообщение — это HTTP-запрос, который поднимает сервис.
"""

from __future__ import annotations

import asyncio
import logging

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.types import Update

from app.state import count_health, mark_update, snapshot
from app.storage import healthcheck, selftest_write

logger = logging.getLogger(__name__)


async def _health(request: web.Request) -> web.Response:
    count_health()
    return web.json_response({"status": "ok", "service": "pocket-wallet-bot"})


async def _diag(request: web.Request) -> web.Response:
    return web.json_response(snapshot())


async def _dbcheck(request: web.Request) -> web.Response:
    """Состояние базы; ``?write=1`` дополнительно проверяет запись."""
    try:
        info = await healthcheck()
        if request.query.get("write", "").lower() in {"1", "true", "yes"}:
            info["write"] = await selftest_write()
    except Exception as error:  # noqa: BLE001 — показываем причину, а не падаем
        logger.exception("Проверка базы провалилась")
        return web.json_response(
            {"ok": False, "error": f"{type(error).__name__}: {error}"},
            status=503,
        )
    return web.json_response({"ok": True, **info})


def make_webhook_handler(
    bot: Bot,
    dispatcher: Dispatcher,
    secret: str,
    ready: asyncio.Event | None = None,
):
    """Обработчик POST /tg/<secret>: отдаём 200 сразу, апдейт — в фоне."""

    async def handler(request: web.Request) -> web.Response:
        if request.match_info.get("secret") != secret:
            return web.json_response({"ok": False}, status=403)

        # Порт открывается раньше, чем база и webhook готовы. Пока не готовы —
        # просим Telegram повторить доставку позже (он умеет это делать).
        if ready is not None and not ready.is_set():
            return web.json_response({"ok": False, "reason": "warming up"}, status=503)

        try:
            payload = await request.json()
        except Exception:  # noqa: BLE001
            return web.json_response({"ok": False}, status=400)

        try:
            update = Update.model_validate(payload, context={"bot": bot})
        except Exception:  # noqa: BLE001
            logger.exception("Не удалось разобрать апдейт")
            return web.json_response({"ok": False}, status=400)

        mark_update()

        # Не держим Telegram в ожидании: холодный старт + сеть могут занять время.
        asyncio.create_task(dispatcher.feed_update(bot, update))
        return web.json_response({"ok": True})

    return handler


async def start_http_server(
    port: int,
    *,
    bot: Bot | None = None,
    dispatcher: Dispatcher | None = None,
    secret: str | None = None,
    ready: asyncio.Event | None = None,
) -> web.AppRunner:
    """Поднимает HTTP-сервер на 0.0.0.0:port и возвращает runner."""
    app = web.Application()
    app.router.add_get("/", _health)
    app.router.add_get("/health", _health)
    app.router.add_get("/diag", _diag)
    app.router.add_get("/dbcheck", _dbcheck)

    if bot is not None and dispatcher is not None and secret:
        app.router.add_post(
            "/tg/{secret}",
            make_webhook_handler(bot, dispatcher, secret, ready),
        )
        logger.info("Webhook-маршрут: POST /tg/<secret>")

    runner = web.AppRunner(app, access_log=None)
    await runner.setup()

    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

    logger.info("HTTP-сервер слушает 0.0.0.0:%s", port)
    return runner
