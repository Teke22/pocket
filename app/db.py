"""Публичный слой доступа к данным.

Реализация выбирается в :mod:`app.storage`:

* задан ``DATABASE_URL`` → Postgres (данные переживают сон/деплой Render);
* иначе → SQLite-файл ``wallet.db``.

Хендлеры используют только этот модуль, поэтому смена базы не требует
правок в бизнес-логике.
"""

from __future__ import annotations

from app.storage import *  # noqa: F401,F403
from app.storage import __all__ as _STORAGE_ALL

__all__ = list(_STORAGE_ALL)
