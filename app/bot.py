"""Фабрика Bot: единые настройки (HTML, прокси) для run.py и утилит."""

from __future__ import annotations

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode

from app.config import get_settings


def create_bot() -> Bot:
    """Создаёт бота с HTML-разметкой и, если задан, прокси из .env."""
    settings = get_settings()
    session = AiohttpSession(proxy=settings.proxy) if settings.proxy else None
    return Bot(
        token=settings.token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        session=session,
    )
