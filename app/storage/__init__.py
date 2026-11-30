"""Слой хранения данных.

Бэкенд выбирается автоматически:

* задан ``DATABASE_URL`` → PostgreSQL (Neon, Supabase, любой Postgres);
* иначе → SQLite-файл ``wallet.db`` рядом с проектом.

Хендлеры работают с публичным фасадом ``app/db.py`` и не знают, какая база
используется: набор функций у обоих бэкендов одинаковый.
"""

from __future__ import annotations

from app.storage.base import (
    BACKEND,
    DATABASE_URL,
    DB_PATH,
    DEFAULT_CATEGORIES,
    DEFAULT_PROFILE,
    FALLBACK_CATEGORY,
    PROFILE_ME,
    PROFILE_WIFE,
    PROFILES,
    describe,
)

if BACKEND == "postgres":
    from app.storage import postgres as _backend
else:
    from app.storage import sqlite as _backend

add_category = _backend.add_category
add_operation = _backend.add_operation
all_operations = _backend.all_operations
clear_all = _backend.clear_all
close = _backend.close
count_operations = _backend.count_operations
delete_category = _backend.delete_category
delete_operation = _backend.delete_operation
ensure_default_categories = _backend.ensure_default_categories
get_balance_state = _backend.get_balance_state
get_category = _backend.get_category
get_operation = _backend.get_operation
healthcheck = _backend.healthcheck
init_db = _backend.init_db
list_categories = _backend.list_categories
list_operations = _backend.list_operations
selftest_write = _backend.selftest_write
set_current_balance = _backend.set_current_balance
totals = _backend.totals
totals_by_category = _backend.totals_by_category

__all__ = [
    "BACKEND",
    "DATABASE_URL",
    "DB_PATH",
    "DEFAULT_CATEGORIES",
    "DEFAULT_PROFILE",
    "FALLBACK_CATEGORY",
    "PROFILES",
    "PROFILE_ME",
    "PROFILE_WIFE",
    "describe",
    "add_category",
    "add_operation",
    "all_operations",
    "clear_all",
    "close",
    "count_operations",
    "delete_category",
    "delete_operation",
    "ensure_default_categories",
    "get_balance_state",
    "get_category",
    "get_operation",
    "healthcheck",
    "init_db",
    "list_categories",
    "list_operations",
    "selftest_write",
    "set_current_balance",
    "totals",
    "totals_by_category",
]
