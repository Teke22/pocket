"""Состояние процесса бота — нужно для диагностики через HTTP (/diag).

На хостинге бывает полезно узнать, что именно сломалось, даже когда бот
не отвечает в Telegram (например, неверный токен или блокировка сети).
"""

from __future__ import annotations

import time

STATE: dict[str, object] = {
    "started_at": time.time(),
    "bot_username": None,
    "mode": None,
    "polling": False,
    "last_error": None,
    "last_error_at": None,
    "access_restricted": None,
    "allowed_ids": [],
    "allowed_usernames": [],
    "last_update_at": None,
    "ready": False,
    "health_requests": 0,
}


def count_health() -> None:
    """Счётчик запросов /health (видно keep-alive в /diag)."""
    STATE["health_requests"] = int(STATE["health_requests"]) + 1

_MODE_POLLING = "polling"
_MODE_WEBHOOK = "webhook"


def set_mode(mode: str) -> None:
    """``polling`` или ``webhook`` — видно в /diag."""
    STATE["mode"] = mode


def set_polling(active: bool) -> None:
    STATE["polling"] = active


def set_username(username: str | None) -> None:
    STATE["bot_username"] = username


def set_ready(ready: bool) -> None:
    """Готов ли бот принимать апдейты (база инициализирована, webhook стоит)."""
    STATE["ready"] = ready


def mark_update() -> None:
    """Фиксирует приём апдейта (видно в /diag как seconds_since_update)."""
    STATE["last_update_at"] = time.time()


def set_error(message: str | None) -> None:
    STATE["last_error"] = message
    STATE["last_error_at"] = time.time() if message else None


def set_access(
    restricted: bool,
    allowed_ids: frozenset[int] | None = None,
    allowed_usernames: frozenset[str] | None = None,
) -> None:
    """Запоминает режим доступа для /diag."""
    STATE["access_restricted"] = restricted
    STATE["allowed_ids"] = sorted(allowed_ids or ())
    STATE["allowed_usernames"] = sorted(allowed_usernames or ())


def _mask(value: str) -> str:
    """``dimitrov_d8`` → ``d***8``."""
    if len(value) <= 3:
        return "***"
    return f"{value[0]}***{value[-1]}"


def snapshot() -> dict[str, object]:
    """Копия состояния, безопасная для JSON."""
    data: dict[str, object] = {
        "started_at": STATE["started_at"],
        "uptime_seconds": int(time.time() - float(STATE["started_at"])),
        "bot_username": STATE["bot_username"],
        "mode": STATE["mode"],
        "ready": STATE["ready"],
        "health_requests": STATE["health_requests"],
        "polling": STATE["polling"],
        "last_error": STATE["last_error"],
        "access": {
            "restricted": STATE["access_restricted"],
            # Публичный эндпоинт: показываем маску, а не полные username.
            "usernames": [_mask(str(name)) for name in STATE["allowed_usernames"]],
            "ids_count": len(STATE["allowed_ids"]),
        },
    }
    if STATE["last_error_at"]:
        data["seconds_since_error"] = int(time.time() - float(STATE["last_error_at"]))
    if STATE["last_update_at"]:
        data["seconds_since_update"] = int(time.time() - float(STATE["last_update_at"]))
    return data
