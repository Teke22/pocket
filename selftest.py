"""Самотест логики без подключения к Telegram.

Запуск:  .venv\\Scripts\\python selftest.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

# Консоль Windows по умолчанию cp1251 — переключаем вывод на UTF-8.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except AttributeError:  # pragma: no cover
    pass

# Настройки для теста: временная БД и фиктивный токен (сеть не используется).
TEST_DB = Path("selftest.db")
if TEST_DB.exists():
    TEST_DB.unlink()

os.environ["DB_PATH"] = str(TEST_DB)
os.environ["BOT_TOKEN"] = "000000:test-token"
os.environ["TIMEZONE"] = "Europe/Moscow"
# Тесты идут на SQLite: пустое значение перекрывает DATABASE_URL из .env
# (load_dotenv не перезаписывает уже заданные переменные окружения).
os.environ["DATABASE_URL"] = ""

from app import db  # noqa: E402
from app.handlers.add import _guess_category, parse_quick, save_operation  # noqa: E402
from app.handlers.history import build_history_text  # noqa: E402
from app.handlers.stats import render_stats  # noqa: E402
from app.handlers import build_router  # noqa: E402
from app.access import is_allowed  # noqa: E402
from app.config import parse_ids, parse_usernames  # noqa: E402
from app.storage import BACKEND, describe  # noqa: E402
import app.storage.sqlite as sqlite_backend  # noqa: E402
import aiosqlite  # noqa: E402
from aiogram.types import User  # noqa: E402
from app.utils.money import format_money, parse_amount  # noqa: E402
from app.utils.timeutil import today_local, utc_now_iso  # noqa: E402

FAILED: list[str] = []


def check(name: str, actual, expected) -> None:
    if actual == expected:
        print(f"  ok   {name}: {actual!r}")
    else:
        FAILED.append(name)
        print(f"  FAIL {name}: получили {actual!r}, ожидали {expected!r}")


def test_access() -> None:
    print("\n[access]")
    check("parse_ids", parse_ids("123, 456"), frozenset({123, 456}))
    check("parse_ids пусто", parse_ids(None), frozenset())
    check(
        "parse_usernames",
        parse_usernames("@Dimitrov_d8, wife"),
        frozenset({"dimitrov_d8", "wife"}),
    )

    owner = User(id=555, is_bot=False, first_name="Test", username="Dimitrov_d8")
    stranger = User(id=777, is_bot=False, first_name="Other", username="other")

    check("пустой список = открыт", is_allowed(owner, frozenset(), frozenset()), True)
    check("по username", is_allowed(owner, frozenset(), frozenset({"dimitrov_d8"})), True)
    check("по id", is_allowed(owner, frozenset({555}), frozenset()), True)
    check("чужой отклонён", is_allowed(stranger, frozenset({555}), frozenset({"dimitrov_d8"})), False)
    check("без username", is_allowed(User(id=9, is_bot=False, first_name="X"), frozenset(), frozenset({"dimitrov_d8"})), False)


def test_parse_amount() -> None:
    print("\n[parse_amount]")
    check("1500", parse_amount("1500"), 150000)
    check("1500,50", parse_amount("1500,50"), 150050)
    check("1500.50", parse_amount("1500.50"), 150050)
    check("1 500", parse_amount("1 500"), 150000)
    check("500₽", parse_amount("500₽"), 50000)
    check("1 000,5 руб", parse_amount("1 000,5 руб"), 100050)
    check("мусор", parse_amount("abc"), None)
    check("ноль", parse_amount("0"), None)
    check("отрицательное", parse_amount("-100"), None)
    check("пустая строка", parse_amount(""), None)
    check("три знака после запятой", parse_amount("10,123"), None)


def test_format_money() -> None:
    print("\n[format_money]")
    check("100000", format_money(100000), "1 000,00 ₽")
    check("50", format_money(50), "0,50 ₽")
    check("отрицательный", format_money(-320050), "-3 200,50 ₽")
    check("со знаком", format_money(150000, with_sign=True), "+1 500,00 ₽")


def test_parse_quick() -> None:
    print("\n[parse_quick]")
    check("-350 обед", parse_quick("-350 обед"), ("expense", 35000, "обед"))
    check("+50000 зарплата", parse_quick("+50000 зарплата"), ("income", 5000000, "зарплата"))
    check("расход 1200 такси", parse_quick("расход 1200 такси"), ("expense", 120000, "такси"))
    check("доход 3000 подработка", parse_quick("доход 3000 подработка"), ("income", 300000, "подработка"))
    check("-350", parse_quick("-350"), ("expense", 35000, None))
    check("без знака", parse_quick("350 обед"), None)
    check("команда", parse_quick("/stats"), None)
    check("текст", parse_quick("привет"), None)


async def test_database() -> None:
    print("\n[database]")
    check("бэкенд по умолчанию", BACKEND, "sqlite")
    check("описание хранилища", describe().startswith("sqlite"), True)
    print(f"       {describe()}")

    await db.init_db()
    await db.ensure_default_categories(1)

    expense_categories = await db.list_categories(1, "expense")
    income_categories = await db.list_categories(1, "income")
    check("категорий расходов", len(expense_categories) > 0, True)
    check("категорий доходов", len(income_categories) > 0, True)

    added = await db.add_category(1, "expense", "🍕 Фастфуд")
    duplicate = await db.add_category(1, "expense", "🍕 Фастфуд")
    check("новая категория", added, True)
    check("дубль категории", duplicate, False)

    day = today_local().isoformat()
    await db.add_operation(
        user_id=1,
        op_type="income",
        amount=5000000,
        category="💼 Зарплата",
        note=None,
        created_at=utc_now_iso(),
        local_date=day,
    )
    await db.add_operation(
        user_id=1,
        op_type="expense",
        amount=35000,
        category="🍔 Еда",
        note="обед",
        created_at=utc_now_iso(),
        local_date=day,
    )
    await db.add_operation(
        user_id=1,
        op_type="expense",
        amount=65000,
        category="🍕 Фастфуд",
        note=None,
        created_at=utc_now_iso(),
        local_date=day,
    )
    # Чужая операция — не должна попадать в отчёты пользователя 1.
    await db.add_operation(
        user_id=2,
        op_type="expense",
        amount=999900,
        category="📦 Прочее",
        note=None,
        created_at=utc_now_iso(),
        local_date=day,
    )

    totals = await db.totals(1, start=day, end=day)
    check("доходы", totals["income"], 5000000)
    check("расходы", totals["expense"], 100000)
    check("баланс", totals["balance"], 4900000)

    by_category = await db.totals_by_category(1, start=day, end=day)
    check("категорий в отчёте", len(by_category), 3)
    check("топ категория", by_category[0]["category"], "💼 Зарплата")

    operations = await db.list_operations(1, limit=10)
    check("история: чужие не видны", len(operations), 3)

    removed = await db.delete_operation(1, operations[0]["id"])
    check("удаление операции", removed, True)
    check("после удаления", len(await db.list_operations(1, limit=10)), 2)

    custom = next(c for c in await db.list_categories(1, "expense") if "Фастфуд" in c["name"])
    deleted_name = await db.delete_category(1, custom["id"])
    check("удаление категории", deleted_name, "🍕 Фастфуд")

    guessed = await _guess_category(1, "expense", "купил еду в магазине")
    check("подбор категории по слову из названия", guessed, "🍔 Еда")
    guessed_taxi = await _guess_category(1, "expense", "поездка на такси домой")
    check("подбор категории по подсказке", guessed_taxi, "🚌 Транспорт")
    fallback = await _guess_category(1, "expense", "непонятно что")
    check("категория по умолчанию", fallback, db.FALLBACK_CATEGORY)


async def test_migration() -> None:
    """Старая база без колонки profile должна мигрировать на «me»."""
    print("\n[migration]")
    legacy = Path("legacy.db")
    for suffix in ("", "-wal", "-shm"):
        path = Path(str(legacy) + suffix)
        if path.exists():
            path.unlink()

    connection = await aiosqlite.connect(legacy)
    await connection.executescript(
        """
        CREATE TABLE operations (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL,
            type       TEXT    NOT NULL,
            amount     INTEGER NOT NULL,
            category   TEXT    NOT NULL,
            note       TEXT,
            created_at TEXT    NOT NULL,
            local_date TEXT    NOT NULL
        );
        """
    )
    await connection.execute(
        """
        INSERT INTO operations (user_id, type, amount, category, created_at, local_date)
        VALUES (1, 'expense', 100, '🍔 Еда', '2026-01-01T00:00:00+00:00', '2026-01-01')
        """
    )
    await connection.commit()
    await connection.close()

    original_path = sqlite_backend.DB_PATH
    sqlite_backend.DB_PATH = str(legacy)
    try:
        await sqlite_backend.init_db()
        row = await sqlite_backend.get_operation(1, 1)
        check("колонка profile добавлена", row is not None and row["profile"], "me")
        totals = await sqlite_backend.totals(1, profile="me")
        check("старая операция попала в «Я»", totals["expense"], 100)
        wife_totals = await sqlite_backend.totals(1, profile="wife")
        check("у жены пусто", wife_totals["expense"], 0)
    finally:
        sqlite_backend.DB_PATH = original_path
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(legacy) + suffix)
            if path.exists():
                path.unlink()


async def test_balance() -> None:
    """«Сколько денег сейчас»: остаток + доходы − расходы, без смешения."""
    print("\n[balance]")
    user = 3
    day = today_local().isoformat()

    state = await db.set_current_balance(user, 100000)
    check("заданный остаток", state["current"], 100000)
    check("opening подобран", state["opening"], 100000)

    await db.add_operation(
        user_id=user,
        op_type="income",
        amount=50000,
        category="💼 Зарплата",
        note=None,
        created_at=utc_now_iso(),
        local_date=day,
    )
    state = await db.get_balance_state(user)
    check("доход увеличил остаток", state["current"], 150000)

    await db.add_operation(
        user_id=user,
        op_type="expense",
        amount=20000,
        category="🍔 Еда",
        note=None,
        created_at=utc_now_iso(),
        local_date=day,
    )
    state = await db.get_balance_state(user)
    check("расход уменьшил остаток", state["current"], 130000)

    state = await db.set_current_balance(user, 1000000)
    check("новый остаток принят", state["current"], 1000000)
    check("opening пересчитан", state["opening"], 970000)

    wife = await db.get_balance_state(user, profile="wife")
    check("у жены свой остаток", wife["current"], 0)

    await db.clear_all(user)
    state = await db.get_balance_state(user)
    check("после очистки остаток 0", state["current"], 0)


async def test_reports() -> None:
    print("\n[reports]")
    text = await render_stats(1, "day")
    check("есть заголовок", "Итоги" in text, True)
    check("есть итог периода", "Итог периода" in text, True)
    check("есть строка денег", "Денег сейчас" in text, True)
    check("экранирование выключено для обычного текста", "<b>" in text, True)

    confirmation = await save_operation(1, "expense", 12345, "🍔 Еда", "тест <b>")
    check("экранирование в подтверждении", "<b>" in confirmation, True)

    history = build_history_text(await db.list_operations(1, limit=10))
    check("история не пуста", "Последние операции" in history, True)
    check("пустая история", build_history_text([]).startswith("📜 История пуста"), True)

    router = build_router()
    check("роутер собран", router.name, "root")


async def main() -> None:
    test_access()
    test_parse_amount()
    test_format_money()
    test_parse_quick()
    await test_database()
    await test_migration()
    await test_balance()
    await test_reports()

    print("\n" + "=" * 60)
    if FAILED:
        print(f"ПРОВАЛЕНО ПРОВЕРОК: {len(FAILED)}")
        for name in FAILED:
            print(f" - {name}")
        raise SystemExit(1)

    print("Все проверки пройдены ✅")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(TEST_DB) + suffix)
            if path.exists():
                path.unlink()
