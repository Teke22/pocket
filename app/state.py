"""Состояние процесса бота — нужно для диагностики через HTTP (/diag).

На хостинге бывает полезно узнать, что именно сломалось, даже когда бот
не отвечает в Telegram (например, неверный токен или блокировка сети).
"""

from __future__ import annotations

import time

STATE: dict[str, object] = {
    "started_at": time.time(),
    "bot_username": None,
    "polling": False,
    "last_error": None,
    "last_error_at": None,
}


def set_polling(active: bool) -> None:
    STATE["polling"] = active


def set_username(username: str | None) -> None:
    STATE["bot_username"] = username


def set_error(message: str | None) -> None:
    STATE["last_error"] = message
    STATE["last_error_at"] = time.time() if message else None


def snapshot() -> dict[str, object]:
    """Копия состояния, безопасная для JSON."""
    data: dict[str, object] = {
        "started_at": STATE["started_at"],
        "uptime_seconds": int(time.time() - float(STATE["started_at"])),
        "bot_username": STATE["bot_username"],
        "polling": STATE["polling"],
        "last_error": STATE["last_error"],
    }
    if STATE["last_error_at"]:
        data["seconds_since_error"] = int(time.time() - float(STATE["last_error_at"]))
    return data
