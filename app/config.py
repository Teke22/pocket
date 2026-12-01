"""Настройки приложения, читаются из переменных окружения (.env)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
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
    #: Внешний адрес сервиса для webhook (если задан — webhook вместо polling).
    webhook_base: str | None = None
    #: Кому разрешено пользоваться ботом (пусто — доступ открыт всем).
    allowed_ids: frozenset[int] = field(default_factory=frozenset)
    allowed_usernames: frozenset[str] = field(default_factory=frozenset)

    @property
    def restricted(self) -> bool:
        return bool(self.allowed_ids or self.allowed_usernames)


def parse_ids(raw: str | None) -> frozenset[int]:
    """``"123, 456"`` → ``{123, 456}``."""
    result: set[int] = set()
    for chunk in re.split(r"[,\s]+", (raw or "").strip()):
        chunk = chunk.strip()
        if chunk.lstrip("-").isdigit():
            result.add(int(chunk))
    return frozenset(result)


def parse_usernames(raw: str | None) -> frozenset[str]:
    """``"@Dimitrov_d8, @wife"`` → ``{"dimitrov_d8", "wife"}``."""
    result = {
        chunk.strip().lstrip("@").lower()
        for chunk in re.split(r"[,\s]+", (raw or "").strip())
        if chunk.strip()
    }
    return frozenset(result)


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
    webhook_base = (os.getenv("WEBHOOK_BASE_URL") or "").strip() or None
    return Settings(
        token=token,
        tz=_load_timezone(tz_name),
        proxy=proxy,
        webhook_base=webhook_base.rstrip("/") if webhook_base else None,
        allowed_ids=parse_ids(os.getenv("ALLOWED_USER_IDS")),
        allowed_usernames=parse_usernames(os.getenv("ALLOWED_USERNAMES")),
    )
