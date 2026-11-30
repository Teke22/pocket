"""Проверка SQL-синтаксиса Postgres-бэкенда без подключения к базе.

Разбирает все строковые константы из `app/storage/postgres.py`, похожие на SQL,
и парсит их диалектом postgres через sqlglot.

    .venv\\Scripts\\python -m pip install sqlglot
    .venv\\Scripts\\python tools\\check_sql.py
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import sqlglot

TARGET = Path(__file__).resolve().parent.parent / "app" / "storage" / "postgres.py"
KEYWORDS = ("SELECT ", "INSERT ", "CREATE ", "DELETE ", "ALTER ", "DROP ", "SHOW ")


def split_statements(script: str) -> list[str]:
    """Режет скрипт на отдельные запросы, выкидывая SQL-комментарии."""
    result: list[str] = []
    for chunk in script.split(";"):
        cleaned = "\n".join(
            line for line in chunk.splitlines() if not line.strip().startswith("--")
        ).strip()
        if cleaned:
            result.append(cleaned)
    return result


def sql_strings(source: str) -> list[str]:
    tree = ast.parse(source)
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value.strip()
            if text.upper().startswith(KEYWORDS):
                found.append(text)
    return found


def main() -> int:
    statements = sql_strings(TARGET.read_text(encoding="utf-8"))
    if not statements:
        print("SQL-строки не найдены — проверьте путь к файлу.")
        return 1

    failed = 0
    for statement in statements:
        head = " ".join(statement.split())[:70]
        try:
            # Многооператорные скрипты (DDL) разбираем по одному.
            for chunk in split_statements(statement):
                sqlglot.parse_one(chunk, dialect="postgres")
        except Exception as error:  # noqa: BLE001
            failed += 1
            print(f"FAIL  {head}…\n      {error}")
        else:
            print(f"ok    {head}…")

    print("\n" + "=" * 60)
    if failed:
        print(f"Ошибок разбора: {failed}")
        return 1
    print(f"Все {len(statements)} SQL-строк(и) разобраны как Postgres ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())
