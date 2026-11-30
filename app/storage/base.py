"""Общие настройки и константы слоя хранения."""

from __future__ import annotations

import os
import urllib.parse

from dotenv import load_dotenv

load_dotenv()

#: Строка подключения Postgres (Neon, Supabase, любой Postgres).
DATABASE_URL = (os.getenv("DATABASE_URL") or "").strip()

#: Файл SQLite — используется, если DATABASE_URL не задан.
DB_PATH = os.getenv("DB_PATH", "wallet.db")

#: Активный бэкенд: postgres, если есть DATABASE_URL, иначе sqlite.
BACKEND = "postgres" if DATABASE_URL else "sqlite"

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

#: Разделы учёта: личные операции и операции жены. Данные не смешиваются.
PROFILE_ME = "me"
PROFILE_WIFE = "wife"
DEFAULT_PROFILE = PROFILE_ME
PROFILES: dict[str, str] = {PROFILE_ME: "💰 Я", PROFILE_WIFE: "👩 Жена"}


def describe() -> str:
    """Короткое описание хранилища для логов (без логина и пароля)."""
    if BACKEND == "sqlite":
        return f"sqlite ({DB_PATH})"

    parts = urllib.parse.urlsplit(DATABASE_URL)
    database = (parts.path or "/db").lstrip("/")
    return f"postgres ({parts.hostname or '?'}/{database})"
