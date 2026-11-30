"""Проверка активного хранилища (SQLite или Postgres) реальным round-trip.

    set DATABASE_URL=postgresql://...      (не обязательно)
    .venv\\Scripts\\python tools\\db_smoke.py

Скрипт берёт бэкенд из окружения/.env, создаёт служебного пользователя с
уникальным id, прогоняет все операции слоя данных и удаляет за собой записи.
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db  # noqa: E402
from app.storage import BACKEND, describe  # noqa: E402
from app.utils.timeutil import today_local, utc_now_iso  # noqa: E402

TEST_USER = -int(time.time())  # отрицательный id, чтобы не пересечься с Telegram
FAILED: list[str] = []


def check(name: str, actual, expected) -> None:
    if actual == expected:
        print(f"  ok   {name}: {actual!r}")
    else:
        FAILED.append(name)
        print(f"  FAIL {name}: получили {actual!r}, ожидали {expected!r}")


async def main() -> int:
    print(f"Бэкенд: {BACKEND}")
    print(f"Хранилище: {describe()}")

    await db.init_db()
    info = await db.healthcheck()
    print(f"healthcheck: {info}")
    check("healthcheck backend", info.get("backend"), BACKEND)

    await db.ensure_default_categories(TEST_USER)
    categories = await db.list_categories(TEST_USER, "expense")
    check("категории созданы", len(categories) > 0, True)

    day = today_local().isoformat()
    op_id = await db.add_operation(
        user_id=TEST_USER,
        op_type="expense",
        amount=12345,
        category="🍔 Еда",
        note="smoke test",
        created_at=utc_now_iso(),
        local_date=day,
    )
    check("операция добавлена", op_id > 0, True)

    totals = await db.totals(TEST_USER, start=day, end=day)
    check("сумма расхода", totals["expense"], 12345)
    check("баланс", totals["balance"], -12345)

    by_category = await db.totals_by_category(TEST_USER, start=day, end=day)
    check("группировка по категориям", by_category[0]["category"], "🍔 Еда")

    found = await db.get_operation(TEST_USER, op_id)
    check("операция читается", found["note"], "smoke test")

    added = await db.add_category(TEST_USER, "expense", "🧪 Тест")
    duplicate = await db.add_category(TEST_USER, "expense", "🧪 Тест")
    check("категория добавлена", added, True)
    check("дубль отклонён", duplicate, False)

    custom = next(c for c in await db.list_categories(TEST_USER, "expense") if c["name"] == "🧪 Тест")
    removed = await db.delete_category(TEST_USER, custom["id"])
    check("категория удалена", removed, "🧪 Тест")

    deleted = await db.delete_operation(TEST_USER, op_id)
    check("операция удалена", deleted, True)
    check("операций не осталось", len(await db.list_operations(TEST_USER, limit=10)), 0)

    # Чистим служебного пользователя целиком.
    for category in await db.list_categories(TEST_USER, "expense"):
        await db.delete_category(TEST_USER, category["id"])
    for category in await db.list_categories(TEST_USER, "income"):
        await db.delete_category(TEST_USER, category["id"])

    await db.close()

    print("\n" + "=" * 60)
    if FAILED:
        print(f"ПРОВАЛЕНО: {len(FAILED)}")
        for name in FAILED:
            print(f" - {name}")
        return 1

    print("Хранилище работает исправно ✅")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
