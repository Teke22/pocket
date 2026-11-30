"""SQLite-бэкенд (локальный запуск, файл wallet.db)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator

import aiosqlite

from app.storage.base import DB_PATH, DEFAULT_CATEGORIES, DEFAULT_PROFILE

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
    profile    TEXT    NOT NULL DEFAULT 'me',
    type       TEXT    NOT NULL CHECK (type IN ('income', 'expense')),
    amount     INTEGER NOT NULL CHECK (amount > 0),
    category   TEXT    NOT NULL,
    note       TEXT,
    created_at TEXT    NOT NULL,
    local_date TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS balances (
    user_id    INTEGER NOT NULL,
    profile    TEXT    NOT NULL DEFAULT 'me',
    opening    INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT    NOT NULL,
    PRIMARY KEY (user_id, profile)
);
"""

INDEXES = """
DROP INDEX IF EXISTS idx_operations_user_date;

CREATE INDEX IF NOT EXISTS idx_operations_user_profile_date
    ON operations (user_id, profile, local_date);

CREATE INDEX IF NOT EXISTS idx_categories_user
    ON categories (user_id, type);
"""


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


async def _migrate(db: aiosqlite.Connection) -> None:
    """Досоздаёт колонку ``profile`` в старых базах."""
    cursor = await db.execute("PRAGMA table_info(operations)")
    columns = {row["name"] for row in await cursor.fetchall()}
    if "profile" not in columns:
        await db.execute(
            "ALTER TABLE operations ADD COLUMN profile TEXT NOT NULL DEFAULT 'me'"
        )


async def init_db() -> None:
    """Создаёт таблицы/индексы и мигрирует старую схему."""
    parent = Path(DB_PATH).expanduser().parent
    if str(parent) not in {"", "."}:
        parent.mkdir(parents=True, exist_ok=True)

    async with connect() as db:
        await db.executescript(SCHEMA)
        await _migrate(db)
        await db.executescript(INDEXES)


async def healthcheck() -> dict[str, Any]:
    async with connect() as db:
        cursor = await db.execute("SELECT COUNT(*) FROM operations")
        row = await cursor.fetchone()
    return {"backend": "sqlite", "path": DB_PATH, "operations": int(row[0] if row else 0)}


async def close() -> None:
    """У SQLite нет пула соединений — закрывать нечего."""
    return None


async def selftest_write() -> bool:
    """Проверка записи: вставка → чтение → удаление служебной операции."""
    async with connect() as db:
        cursor = await db.execute(
            """
            INSERT INTO operations
                (user_id, profile, type, amount, category, note, created_at, local_date)
            VALUES (-1, 'me', 'expense', 1, 'selftest', 'selftest', ?, '1970-01-01')
            """,
            ("1970-01-01T00:00:00+00:00",),
        )
        op_id = int(cursor.lastrowid or 0)

        cursor = await db.execute(
            "SELECT note FROM operations WHERE id = ? AND user_id = -1",
            (op_id,),
        )
        row = await cursor.fetchone()
        await db.execute("DELETE FROM operations WHERE id = ?", (op_id,))

        # Проверяем и таблицу остатков.
        await db.execute(
            """
            INSERT INTO balances (user_id, profile, opening, updated_at)
            VALUES (-1, 'me', 123, '1970-01-01T00:00:00+00:00')
            ON CONFLICT (user_id, profile) DO UPDATE SET opening = excluded.opening
            """
        )
        cursor = await db.execute(
            "SELECT opening FROM balances WHERE user_id = -1 AND profile = 'me'"
        )
        balance = await cursor.fetchone()
        await db.execute("DELETE FROM balances WHERE user_id = -1")

    return bool(row) and row["note"] == "selftest" and int(balance[0] if balance else 0) == 123


# --------------------------------------------------------------------------- #
# Категории
# --------------------------------------------------------------------------- #


async def ensure_default_categories(user_id: int) -> None:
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
    async with connect() as db:
        cursor = await db.execute(
            "INSERT OR IGNORE INTO categories (user_id, type, name) VALUES (?, ?, ?)",
            (user_id, op_type, name.strip()),
        )
        return cursor.rowcount > 0


async def delete_category(user_id: int, category_id: int) -> str | None:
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
    profile: str = DEFAULT_PROFILE,
) -> int:
    async with connect() as db:
        cursor = await db.execute(
            """
            INSERT INTO operations
                (user_id, profile, type, amount, category, note, created_at, local_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, profile, op_type, amount, category, note, created_at, local_date),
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


async def count_operations(user_id: int, profile: str | None = None) -> int:
    async with connect() as db:
        if profile is None:
            cursor = await db.execute(
                "SELECT COUNT(*) FROM operations WHERE user_id = ?", (user_id,)
            )
        else:
            cursor = await db.execute(
                "SELECT COUNT(*) FROM operations WHERE user_id = ? AND profile = ?",
                (user_id, profile),
            )
        row = await cursor.fetchone()
    return int(row[0] if row else 0)


async def clear_all(user_id: int, profile: str | None = None) -> dict[str, int]:
    """Удаляет операции (и категории, если чистим всё), возвращает счётчики."""
    async with connect() as db:
        cursor = await db.execute(
            "SELECT COUNT(*) FROM operations WHERE user_id = ?"
            + ("" if profile is None else " AND profile = ?"),
            (user_id,) if profile is None else (user_id, profile),
        )
        operations = int((await cursor.fetchone())[0] or 0)

        cursor = await db.execute(
            "SELECT COUNT(*) FROM categories WHERE user_id = ?", (user_id,)
        )
        categories = int((await cursor.fetchone())[0] or 0)

        if profile is None:
            await db.execute("DELETE FROM operations WHERE user_id = ?", (user_id,))
            await db.execute("DELETE FROM categories WHERE user_id = ?", (user_id,))
            await db.execute("DELETE FROM balances WHERE user_id = ?", (user_id,))
        else:
            await db.execute(
                "DELETE FROM operations WHERE user_id = ? AND profile = ?",
                (user_id, profile),
            )
            await db.execute(
                "DELETE FROM balances WHERE user_id = ? AND profile = ?",
                (user_id, profile),
            )

    if profile is None:
        await ensure_default_categories(user_id)
        return {"operations": operations, "categories": categories}

    return {"operations": operations, "categories": 0}


async def get_balance_state(
    user_id: int,
    profile: str = DEFAULT_PROFILE,
) -> dict[str, Any]:
    """Текущие деньги: начальный остаток + все доходы − все расходы."""
    totals_now = await totals(user_id, profile=profile)

    async with connect() as db:
        cursor = await db.execute(
            "SELECT opening, updated_at FROM balances WHERE user_id = ? AND profile = ?",
            (user_id, profile),
        )
        row = await cursor.fetchone()

    opening = int(row["opening"]) if row else 0
    return {
        "opening": opening,
        "income": totals_now["income"],
        "expense": totals_now["expense"],
        "current": opening + totals_now["income"] - totals_now["expense"],
        "updated_at": row["updated_at"] if row else None,
    }


async def set_current_balance(
    user_id: int,
    amount: int,
    profile: str = DEFAULT_PROFILE,
) -> dict[str, Any]:
    """Сохраняет «сколько денег сейчас» и возвращает новое состояние."""
    totals_now = await totals(user_id, profile=profile)
    opening = amount - (totals_now["income"] - totals_now["expense"])
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")

    async with connect() as db:
        await db.execute(
            """
            INSERT INTO balances (user_id, profile, opening, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (user_id, profile) DO UPDATE SET
                opening = excluded.opening,
                updated_at = excluded.updated_at
            """,
            (user_id, profile, opening, stamp),
        )

    return await get_balance_state(user_id, profile)


async def list_operations(
    user_id: int,
    limit: int = 10,
    profile: str = DEFAULT_PROFILE,
) -> list[dict[str, Any]]:
    async with connect() as db:
        cursor = await db.execute(
            """
            SELECT * FROM operations
            WHERE user_id = ? AND profile = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (user_id, profile, limit),
        )
        return [dict(row) for row in await cursor.fetchall()]


async def all_operations(user_id: int) -> list[dict[str, Any]]:
    """Все операции пользователя по обоим разделам — для экспорта."""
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
    profile: str = DEFAULT_PROFILE,
) -> dict[str, int]:
    async with connect() as db:
        cursor = await db.execute(
            """
            SELECT type, SUM(amount) AS total
            FROM operations
            WHERE user_id = :user_id
              AND profile = :profile
              AND (:start IS NULL OR local_date >= :start)
              AND (:end IS NULL OR local_date <= :end)
            GROUP BY type
            """,
            {"user_id": user_id, "profile": profile, "start": start, "end": end},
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
    profile: str = DEFAULT_PROFILE,
) -> list[dict[str, Any]]:
    async with connect() as db:
        cursor = await db.execute(
            """
            SELECT type, category, SUM(amount) AS total, COUNT(*) AS cnt
            FROM operations
            WHERE user_id = :user_id
              AND profile = :profile
              AND (:start IS NULL OR local_date >= :start)
              AND (:end IS NULL OR local_date <= :end)
            GROUP BY type, category
            ORDER BY total DESC
            """,
            {"user_id": user_id, "profile": profile, "start": start, "end": end},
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
