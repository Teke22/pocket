"""Слой доступа к базе данных (SQLite через aiosqlite)."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

import aiosqlite
from dotenv import load_dotenv

load_dotenv()

DB_PATH = os.getenv("DB_PATH", "wallet.db")

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS categories (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    type    TEXT    NOT NULL CHECK (type IN ('income', 'expense')),
    name    TEXT    NOT NULL,
    UNIQUE (user_id, type, name)
);

CREATE TABLE IF NOT EXISTS operations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    type       TEXT    NOT NULL CHECK (type IN ('income', 'expense')),
    amount     INTEGER NOT NULL CHECK (amount > 0),
    category   TEXT    NOT NULL,
    note       TEXT,
    created_at TEXT    NOT NULL,
    local_date TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_operations_user_date
    ON operations (user_id, local_date);

CREATE INDEX IF NOT EXISTS idx_categories_user
    ON categories (user_id, type);
"""

DEFAULT_CATEGORIES: dict[str, list[str]] = {
    "expense": [
        "🍔 Еда",
        "🏠 Жильё",
        "🚌 Транспорт",
        "🛍 Покупки",
        "💊 Здоровье",
        "🎉 Развлечения",
        "📱 Связь и интернет",
        "✈️ Путешествия",
        "📦 Прочее",
    ],
    "income": [
        "💼 Зарплата",
        "💻 Фриланс",
        "🎁 Подарки",
        "📈 Инвестиции",
        "💰 Проценты",
        "📦 Прочее",
    ],
}

FALLBACK_CATEGORY = "📦 Прочее"


@asynccontextmanager
async def connect() -> AsyncIterator[aiosqlite.Connection]:
    """Открывает соединение, коммитит при успехе и закрывает всегда."""
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    try:
        yield db
        await db.commit()
    finally:
        await db.close()


async def init_db() -> None:
    """Создаёт таблицы и индексы, если их ещё нет."""
    # На хостинге база может лежать на примонтированном диске — каталог
    # нужно создать заранее (например, /var/data/wallet.db на Render).
    parent = Path(DB_PATH).expanduser().parent
    if str(parent) not in {"", "."}:
        parent.mkdir(parents=True, exist_ok=True)

    async with connect() as db:
        await db.executescript(SCHEMA)


# --------------------------------------------------------------------------- #
# Категории
# --------------------------------------------------------------------------- #


async def ensure_default_categories(user_id: int) -> None:
    """Досоздаёт стандартные категории пользователю (без дублей)."""
    async with connect() as db:
        rows = [
            (user_id, op_type, name)
            for op_type, names in DEFAULT_CATEGORIES.items()
            for name in names
        ]
        await db.executemany(
            "INSERT OR IGNORE INTO categories (user_id, type, name) VALUES (?, ?, ?)",
            rows,
        )


async def list_categories(user_id: int, op_type: str) -> list[dict[str, Any]]:
    async with connect() as db:
        cursor = await db.execute(
            "SELECT id, name FROM categories WHERE user_id = ? AND type = ? ORDER BY id",
            (user_id, op_type),
        )
        return [dict(row) for row in await cursor.fetchall()]


async def get_category(user_id: int, category_id: int) -> dict[str, Any] | None:
    async with connect() as db:
        cursor = await db.execute(
            "SELECT id, name, type FROM categories WHERE id = ? AND user_id = ?",
            (category_id, user_id),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None


async def add_category(user_id: int, op_type: str, name: str) -> bool:
    """Добавляет категорию. ``False`` — если такая уже есть."""
    async with connect() as db:
        cursor = await db.execute(
            "INSERT OR IGNORE INTO categories (user_id, type, name) VALUES (?, ?, ?)",
            (user_id, op_type, name.strip()),
        )
        return cursor.rowcount > 0


async def delete_category(user_id: int, category_id: int) -> str | None:
    """Удаляет категорию и возвращает её название (или ``None``)."""
    async with connect() as db:
        cursor = await db.execute(
            "SELECT name FROM categories WHERE id = ? AND user_id = ?",
            (category_id, user_id),
        )
        row = await cursor.fetchone()
        if row is None:
            return None

        await db.execute(
            "DELETE FROM categories WHERE id = ? AND user_id = ?",
            (category_id, user_id),
        )
        return row["name"]


# --------------------------------------------------------------------------- #
# Операции
# --------------------------------------------------------------------------- #


async def add_operation(
    *,
    user_id: int,
    op_type: str,
    amount: int,
    category: str,
    note: str | None,
    created_at: str,
    local_date: str,
) -> int:
    async with connect() as db:
        cursor = await db.execute(
            """
            INSERT INTO operations
                (user_id, type, amount, category, note, created_at, local_date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, op_type, amount, category, note, created_at, local_date),
        )
        return int(cursor.lastrowid or 0)


async def get_operation(user_id: int, op_id: int) -> dict[str, Any] | None:
    async with connect() as db:
        cursor = await db.execute(
            "SELECT * FROM operations WHERE id = ? AND user_id = ?",
            (op_id, user_id),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None


async def delete_operation(user_id: int, op_id: int) -> bool:
    async with connect() as db:
        cursor = await db.execute(
            "DELETE FROM operations WHERE id = ? AND user_id = ?",
            (op_id, user_id),
        )
        return cursor.rowcount > 0


async def list_operations(user_id: int, limit: int = 10) -> list[dict[str, Any]]:
    async with connect() as db:
        cursor = await db.execute(
            """
            SELECT * FROM operations
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (user_id, limit),
        )
        return [dict(row) for row in await cursor.fetchall()]


async def all_operations(user_id: int) -> list[dict[str, Any]]:
    async with connect() as db:
        cursor = await db.execute(
            "SELECT * FROM operations WHERE user_id = ? ORDER BY created_at ASC, id ASC",
            (user_id,),
        )
        return [dict(row) for row in await cursor.fetchall()]


async def totals(
    user_id: int,
    start: str | None = None,
    end: str | None = None,
) -> dict[str, int]:
    """Суммы по типам за период (границы — даты ``YYYY-MM-DD``)."""
    async with connect() as db:
        cursor = await db.execute(
            """
            SELECT type, SUM(amount) AS total
            FROM operations
            WHERE user_id = :user_id
              AND (:start IS NULL OR local_date >= :start)
              AND (:end IS NULL OR local_date <= :end)
            GROUP BY type
            """,
            {"user_id": user_id, "start": start, "end": end},
        )
        rows = await cursor.fetchall()

    result = {"income": 0, "expense": 0}
    for row in rows:
        result[row["type"]] = int(row["total"] or 0)

    result["balance"] = result["income"] - result["expense"]
    return result


async def totals_by_category(
    user_id: int,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    """Суммы по категориям за период, по убыванию."""
    async with connect() as db:
        cursor = await db.execute(
            """
            SELECT type, category, SUM(amount) AS total, COUNT(*) AS cnt
            FROM operations
            WHERE user_id = :user_id
              AND (:start IS NULL OR local_date >= :start)
              AND (:end IS NULL OR local_date <= :end)
            GROUP BY type, category
            ORDER BY total DESC
            """,
            {"user_id": user_id, "start": start, "end": end},
        )
        return [
            {
                "type": row["type"],
                "category": row["category"],
                "total": int(row["total"] or 0),
                "count": int(row["cnt"] or 0),
            }
            for row in await cursor.fetchall()
        ]
