"""Ограничение доступа к боту.

По умолчанию бот открыт для всех. Чтобы закрыть его владельцу (и, например,
жене), задайте в переменных окружения:

* ``ALLOWED_USER_IDS`` — числовые Telegram ID через запятую (надёжный способ);
* ``ALLOWED_USERNAMES`` — username через запятую как временная альтернатива
  (``@username`` / ``username``), удобно, когда ID ещё неизвестен.

Достаточно совпадения по любому из списков.
"""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, User

logger = logging.getLogger(__name__)

DENIED_TEXT = (
    "🔒 Бот приватный — доступ только у владельца.\n\n"
    "Ваш Telegram ID: <code>{user_id}</code>\n"
    "Если это ваш бот, пришлите владельцу этот ID или username @{username}, "
    "чтобы он добавил вас в список доступа."
)


def is_allowed(
    user: User | None,
    allowed_ids: frozenset[int],
    allowed_usernames: frozenset[str],
) -> bool:
    """Проверяет, есть ли у пользователя доступ."""
    if not allowed_ids and not allowed_usernames:
        return True  # бот открыт для всех

    if user is None:
        return False
    if user.id in allowed_ids:
        return True

    username = (user.username or "").lower()
    return bool(username) and username in allowed_usernames


class AccessMiddleware(BaseMiddleware):
    """Пускает дальше только разрешённых пользователей."""

    def __init__(
        self,
        allowed_ids: frozenset[int] = frozenset(),
        allowed_usernames: frozenset[str] = frozenset(),
    ) -> None:
        self.allowed_ids = allowed_ids
        self.allowed_usernames = allowed_usernames

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if is_allowed(user, self.allowed_ids, self.allowed_usernames):
            return await handler(event, data)

        logger.warning(
            "Доступ закрыт: user_id=%s username=%s",
            getattr(user, "id", None),
            getattr(user, "username", None),
        )

        if isinstance(event, Message):
            try:
                await event.answer(
                    DENIED_TEXT.format(
                        user_id=getattr(user, "id", "?"),
                        username=getattr(user, "username", None) or "без_username",
                    )
                )
            except Exception:  # noqa: BLE001 — не роняем апдейт
                pass
        elif isinstance(event, CallbackQuery):
            try:
                await event.answer("🔒 Бот приватный", show_alert=True)
            except Exception:  # noqa: BLE001
                pass

        return None
