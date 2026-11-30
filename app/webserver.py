"""Мини-HTTP-сервер для хостинга (Render): health-check и диагностика.

Render для web-сервисов требует, чтобы процесс слушал порт из $PORT.
Бот работает через long polling, поэтому HTTP-порт нужен, чтобы платформа
видела живой сервис:

* ``/health``  — всегда 200, если процесс жив (это дёргает Render);
* ``/diag``    — состояние бота: username, polling, последняя ошибка;
* ``/dbcheck`` — реальный запрос к базе: бэкенд, версия, количество операций.
"""

from __future__ import annotations

import logging

from aiohttp import web

from app.state import snapshot
from app.storage import healthcheck, selftest_write

logger = logging.getLogger(__name__)


async def _health(request: web.Request) -> web.Response:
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


async def start_health_server(port: int) -> web.AppRunner:
    """Поднимает HTTP-сервер на 0.0.0.0:port и возвращает runner."""
    app = web.Application()
    app.router.add_get("/", _health)
    app.router.add_get("/health", _health)
    app.router.add_get("/diag", _diag)
    app.router.add_get("/dbcheck", _dbcheck)

    runner = web.AppRunner(app, access_log=None)
    await runner.setup()

    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

    logger.info("Health-check сервер слушает 0.0.0.0:%s", port)
    return runner
