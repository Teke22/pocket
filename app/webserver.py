"""Мини-HTTP-сервер для Render (health-check и «keep alive»).

Render для web-сервисов требует, чтобы процесс слушал порт из $PORT.
Бот работает через long polling, поэтому HTTP-порт нужен только чтобы
платформа видела живой сервис и не убивала его по таймауту.
"""

from __future__ import annotations

import logging

from aiohttp import web

logger = logging.getLogger(__name__)


async def _health(request: web.Request) -> web.Response:
    return web.json_response(
        {"status": "ok", "service": "pocket-wallet-bot"},
    )


async def start_health_server(port: int) -> web.AppRunner:
    """Поднимает HTTP-сервер на 0.0.0.0:port и возвращает runner."""
    app = web.Application()
    app.router.add_get("/", _health)
    app.router.add_get("/health", _health)

    runner = web.AppRunner(app, access_log=None)
    await runner.setup()

    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

    logger.info("Health-check сервер слушает 0.0.0.0:%s", port)
    return runner
