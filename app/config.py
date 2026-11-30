"""Настройки приложения, читаются из переменных окружения (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta, timezone, tzinfo
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv

load_dotenv()

DEFAULT_TIMEZONE = "Europe/Moscow"


@dataclass(frozen=True)
class Settings:
    """Настройки, необходимые приложению."""

    token: str
    tz: tzinfo
    proxy: str | None = None


def _load_timezone(name: str) -> tzinfo:
    """Пытается загрузить пояс, иначе откатывается к MSK (UTC+3) и UTC."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        pass

    try:
        return ZoneInfo(DEFAULT_TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        # На Windows без пакета tzdata базы часовых поясов может не быть.
        return timezone(timedelta(hours=3), "MSK")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Возвращает настройки (кэшируются после первого вызова)."""
    token = (os.getenv("BOT_TOKEN") or "").strip()
    if not token:
        raise RuntimeError(
            "BOT_TOKEN не задан. Скопируйте .env.example в .env и укажите токен из @BotFather."
        )

    tz_name = (os.getenv("TIMEZONE") or DEFAULT_TIMEZONE).strip() or DEFAULT_TIMEZONE
    proxy = (os.getenv("PROXY_URL") or "").strip() or None
    return Settings(token=token, tz=_load_timezone(tz_name), proxy=proxy)
