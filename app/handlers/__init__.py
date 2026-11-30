"""Регистрация хендлеров."""

from __future__ import annotations

from aiogram import Router

from app.handlers import add, categories, data, history, money, start, stats, wife


def build_router() -> Router:
    """Собирает все роутеры в один.

    Порядок важен: сначала команды и кнопки меню, а «быстрый ввод» текстом
    (ловит любое сообщение) — в самом конце.
    """
    root = Router(name="root")
    root.include_routers(
        start.router,
        stats.router,
        history.router,
        categories.router,
        wife.router,
        money.router,
        data.router,
        add.router,
    )
    return root
