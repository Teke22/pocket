"""PostgreSQL-бэкенд (Neon, Supabase, любой Postgres) — данные переживают
сон и передеплой бесплатного инстанса Render.
"""

from __future__ import annotations

import urllib.parse
from datetime import datetime, timezone
from typing import Any

import asyncpg

from app.storage.base import DATABASE_URL, DEFAULT_CATEGORIES, DEFAULT_PROFILE

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id      BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL,
    type    TEXT   NOT NULL CHECK (type IN ('income', 'expense')),
    name    TEXT   NOT NULL,
    UNIQUE (user_id, type, name)
);

CREATE TABLE IF NOT EXISTS operations (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT NOT NULL,
    profile    TEXT   NOT NULL DEFAULT 'me',
    type       TEXT   NOT NULL CHECK (type IN ('income', 'expense')),
    amount     BIGINT NOT NULL CHECK (amount > 0),
    category   TEXT   NOT NULL,
    note       TEXT,
    created_at TEXT   NOT NULL,
    local_date TEXT   NOT NULL
);

CREATE TABLE IF NOT EXISTS balances (
    user_id    BIGINT NOT NULL,
    profile    TEXT   NOT NULL DEFAULT 'me',
    opening    BIGINT NOT NULL DEFAULT 0,
    updated_at TEXT   NOT NULL,
    PRIMARY KEY (user_id, profile)
);

-- Миграция старых баз: колонка раздела (me / wife).
ALTER TABLE operations ADD COLUMN IF NOT EXISTS profile TEXT NOT NULL DEFAULT 'me';

DROP INDEX IF EXISTS idx_operations_user_date;

CREATE INDEX IF NOT EXISTS idx_operations_user_profile_date
    ON operations (user_id, profile, local_date);

CREATE INDEX IF NOT EXISTS idx_categories_user
    ON categories (user_id, type);
"""

_pool: asyncpg.Pool | None = None


def _parse_dsn() -> tuple[str, object | None]:
    """Приводит DATABASE_URL к виду, который понимает asyncpg.

    libpq-параметры (``sslmode=require`` и т.п.) asyncpg не принимает —
    вырезаем их из строки и превращаем в аргумент ``ssl``.
    """
    parts = urllib.parse.urlsplit(DATABASE_URL)
    query = urllib.parse.parse_qsl(parts.query)
    sslmode: str | None = None
    kept: list[tuple[str, str]] = []

    for key, value in query:
        if key == "sslmode":
            sslmode = value
        elif key in {"sslcert", "sslkey", "sslrootcert", "channel_binding"}:
            continue
        else:
            kept.append((key, value))

    dsn = urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(kept), parts.fragment)
    )

    if sslmode is None:
        # Локальный Postgres обычно без TLS, облачный (Neon/Supabase) — с TLS.
        local_hosts = {"localhost", "127.0.0.1", "::1", "db", "postgres"}
        ssl: object | None = None if (parts.hostname or "") in local_hosts else True
    else:
        ssl = None if sslmode in {"disable", "allow"} else True

    return dsn, ssl


async def get_pool() -> asyncpg.Pool:
    """Ленивый пул соединений (один на процесс)."""
    global _pool
    if _pool is None:
        dsn, ssl = _parse_dsn()
        _pool = await asyncpg.create_pool(
            dsn=dsn,
            ssl=ssl,
            min_size=1,
            max_size=5,
            timeout=30,
            command_timeout=60,
            # Пулеры (Neon PgBouncer, Supabase pooler) не поддерживают
            # кэш подготовленных выражений — отключаем для совместимости.
            statement_cache_size=0,
        )
    return _pool


async def close() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def init_db() -> None:
    pool = await get_pool()
    await pool.execute(SCHEMA)


async def healthcheck() -> dict[str, Any]:
    pool = await get_pool()
    # current_setting() вместо SHOW — SHOW плохо дружит с пулерами соединений.
    version = str(await pool.fetchval("SELECT current_setting('server_version')"))
    total = await pool.fetchval("SELECT COUNT(*) FROM operations")
    return {"backend": "postgres", "postgres_version": version, "operations": int(total or 0)}


async def selftest_write() -> bool:
    """Проверка записи: вставка → чтение → удаление служебной операции."""
    pool = await get_pool()
    op_id = await pool.fetchval(
        """
        INSERT INTO operations
            (user_id, profile, type, amount, category, note, created_at, local_date)
        VALUES (-1, 'me', 'expense', 1, 'selftest', 'selftest', $1, '1970-01-01')
        RETURNING id
        """,
        "1970-01-01T00:00:00+00:00",
    )
    try:
        note = await pool.fetchval(
            "SELECT note FROM operations WHERE id = $1 AND user_id = -1",
            op_id,
        )
    finally:
        await pool.execute("DELETE FROM operations WHERE id = $1", op_id)

    # Проверяем и таблицу остатков (balances).
    await pool.execute(
        """
        INSERT INTO balances (user_id, profile, opening, updated_at)
        VALUES (-1, 'me', 123, $1)
        ON CONFLICT (user_id, profile) DO UPDATE SET
            opening = excluded.opening,
            updated_at = excluded.updated_at
        """,
        "1970-01-01T00:00:00+00:00",
    )
    try:
        opening = await pool.fetchval(
            "SELECT opening FROM balances WHERE user_id = -1 AND profile = 'me'"
        )
    finally:
        await pool.execute("DELETE FROM balances WHERE user_id = -1")

    return note == "selftest" and int(opening or 0) == 123


# --------------------------------------------------------------------------- #
# Категории
# --------------------------------------------------------------------------- #


async def ensure_default_categories(user_id: int) -> None:
    rows = [
        (user_id, op_type, name)
        for op_type, names in DEFAULT_CATEGORIES.items()
        for name in names
    ]
    pool = await get_pool()
    await pool.executemany(
        "INSERT INTO categories (user_id, type, name) VALUES ($1, $2, $3)"
        " ON CONFLICT DO NOTHING",
        rows,
    )


async def list_categories(user_id: int, op_type: str) -> list[dict[str, Any]]:
    pool = await get_pool()
    rows = await pool.fetch(
        "SELECT id, name FROM categories WHERE user_id = $1 AND type = $2 ORDER BY id",
        user_id,
        op_type,
    )
    return [dict(row) for row in rows]


async def get_category(user_id: int, category_id: int) -> dict[str, Any] | None:
    pool = await get_pool()
    row = await pool.fetchrow(
        "SELECT id, name, type FROM categories WHERE id = $1 AND user_id = $2",
        int(category_id),
        user_id,
    )
    return dict(row) if row else None


async def add_category(user_id: int, op_type: str, name: str) -> bool:
    pool = await get_pool()
    row = await pool.fetchrow(
        "INSERT INTO categories (user_id, type, name) VALUES ($1, $2, $3)"
        " ON CONFLICT DO NOTHING RETURNING id",
        user_id,
        op_type,
        name.strip(),
    )
    return row is not None


async def delete_category(user_id: int, category_id: int) -> str | None:
    pool = await get_pool()
    row = await pool.fetchrow(
        "DELETE FROM categories WHERE id = $1 AND user_id = $2 RETURNING name",
        int(category_id),
        user_id,
    )
    return str(row["name"]) if row else None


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
    pool = await get_pool()
    row = await pool.fetchrow(
        """
        INSERT INTO operations
            (user_id, profile, type, amount, category, note, created_at, local_date)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
        RETURNING id
        """,
        user_id,
        profile,
        op_type,
        amount,
        category,
        note,
        created_at,
        local_date,
    )
    return int(row["id"]) if row else 0


async def get_operation(user_id: int, op_id: int) -> dict[str, Any] | None:
    pool = await get_pool()
    row = await pool.fetchrow(
        "SELECT * FROM operations WHERE id = $1 AND user_id = $2",
        int(op_id),
        user_id,
    )
    return dict(row) if row else None


async def delete_operation(user_id: int, op_id: int) -> bool:
    pool = await get_pool()
    status = await pool.execute(
        "DELETE FROM operations WHERE id = $1 AND user_id = $2",
        int(op_id),
        user_id,
    )
    return status.endswith(" 1")


async def count_operations(user_id: int, profile: str | None = None) -> int:
    pool = await get_pool()
    if profile is None:
        total = await pool.fetchval(
            "SELECT COUNT(*) FROM operations WHERE user_id = $1", user_id
        )
    else:
        total = await pool.fetchval(
            "SELECT COUNT(*) FROM operations WHERE user_id = $1 AND profile = $2",
            user_id,
            profile,
        )
    return int(total or 0)


async def clear_all(user_id: int, profile: str | None = None) -> dict[str, int]:
    """Удаляет операции (и категории, если чистим всё), возвращает счётчики."""
    pool = await get_pool()
    operations = await count_operations(user_id, profile)

    if profile is None:
        categories = int(
            await pool.fetchval(
                "SELECT COUNT(*) FROM categories WHERE user_id = $1", user_id
            )
            or 0
        )
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("DELETE FROM operations WHERE user_id = $1", user_id)
                await conn.execute("DELETE FROM categories WHERE user_id = $1", user_id)
                await conn.execute("DELETE FROM balances WHERE user_id = $1", user_id)
        await ensure_default_categories(user_id)
        return {"operations": operations, "categories": categories}

    await pool.execute(
        "DELETE FROM operations WHERE user_id = $1 AND profile = $2",
        user_id,
        profile,
    )
    await pool.execute(
        "DELETE FROM balances WHERE user_id = $1 AND profile = $2",
        user_id,
        profile,
    )
    return {"operations": operations, "categories": 0}


async def get_balance_state(
    user_id: int,
    profile: str = DEFAULT_PROFILE,
) -> dict[str, Any]:
    """Текущие деньги: начальный остаток + все доходы − все расходы."""
    pool = await get_pool()
    totals_now = await totals(user_id, profile=profile)
    row = await pool.fetchrow(
        "SELECT opening, updated_at FROM balances WHERE user_id = $1 AND profile = $2",
        user_id,
        profile,
    )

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
    pool = await get_pool()
    totals_now = await totals(user_id, profile=profile)
    opening = amount - (totals_now["income"] - totals_now["expense"])

    await pool.execute(
        """
        INSERT INTO balances (user_id, profile, opening, updated_at)
        VALUES ($1, $2, $3, $4)
        ON CONFLICT (user_id, profile) DO UPDATE SET
            opening = excluded.opening,
            updated_at = excluded.updated_at
        """,
        user_id,
        profile,
        opening,
        datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )

    return await get_balance_state(user_id, profile)


async def list_operations(
    user_id: int,
    limit: int = 10,
    profile: str = DEFAULT_PROFILE,
) -> list[dict[str, Any]]:
    pool = await get_pool()
    rows = await pool.fetch(
        """
        SELECT * FROM operations
        WHERE user_id = $1 AND profile = $2
        ORDER BY created_at DESC, id DESC
        LIMIT $3
        """,
        user_id,
        profile,
        int(limit),
    )
    return [dict(row) for row in rows]


async def all_operations(user_id: int) -> list[dict[str, Any]]:
    """Все операции пользователя по обоим разделам — для экспорта."""
    pool = await get_pool()
    rows = await pool.fetch(
        "SELECT * FROM operations WHERE user_id = $1 ORDER BY created_at ASC, id ASC",
        user_id,
    )
    return [dict(row) for row in rows]


async def totals(
    user_id: int,
    start: str | None = None,
    end: str | None = None,
    profile: str = DEFAULT_PROFILE,
) -> dict[str, int]:
    pool = await get_pool()
    rows = await pool.fetch(
        """
        SELECT type, SUM(amount)::bigint AS total
        FROM operations
        WHERE user_id = $1
          AND profile = $2
          AND ($3::text IS NULL OR local_date >= $3)
          AND ($4::text IS NULL OR local_date <= $4)
        GROUP BY type
        """,
        user_id,
        profile,
        start,
        end,
    )

    result = {"income": 0, "expense": 0}
    for row in rows:
        result[str(row["type"])] = int(row["total"] or 0)

    result["balance"] = result["income"] - result["expense"]
    return result


async def totals_by_category(
    user_id: int,
    start: str | None = None,
    end: str | None = None,
    profile: str = DEFAULT_PROFILE,
) -> list[dict[str, Any]]:
    pool = await get_pool()
    rows = await pool.fetch(
        """
        SELECT type, category, SUM(amount)::bigint AS total, COUNT(*)::int AS cnt
        FROM operations
        WHERE user_id = $1
          AND profile = $2
          AND ($3::text IS NULL OR local_date >= $3)
          AND ($4::text IS NULL OR local_date <= $4)
        GROUP BY type, category
        ORDER BY total DESC
        """,
        user_id,
        profile,
        start,
        end,
    )
    return [
        {
            "type": row["type"],
            "category": row["category"],
            "total": int(row["total"] or 0),
            "count": int(row["cnt"] or 0),
        }
        for row in rows
    ]
