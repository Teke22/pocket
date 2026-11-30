"""Быстрая проверка токена из .env — печатает имя бота и завершается."""

from __future__ import annotations

import asyncio
import sys

from aiogram.exceptions import TelegramNetworkError, TelegramUnauthorizedError

from app.bot import create_bot


async def main() -> int:
    bot = create_bot()
    try:
        me = await bot.get_me()
        print(f"Токен рабочий: @{me.username} — {me.full_name} (id={me.id})")
        return 0
    except TelegramUnauthorizedError:
        print("Токен не принят Telegram. Проверьте BOT_TOKEN в .env (или перевыпустите в @BotFather).")
        return 1
    except TelegramNetworkError as error:
        print(
            f"Нет связи с api.telegram.org: {error}\n"
            "Токен проверить не удалось. Нужен VPN или прокси — добавьте в .env, например:\n"
            "  PROXY_URL=socks5://user:pass@host:1080"
        )
        return 1
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except RuntimeError as error:
        print(f"Ошибка: {error}")
        sys.exit(1)
