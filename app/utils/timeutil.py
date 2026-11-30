"""Работа с датами и часовым поясом пользователя."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone, tzinfo

from app.config import get_settings

PERIOD_TITLES = {
    "day": "сегодня",
    "week": "неделю",
    "month": "месяц",
    "year": "год",
    "all": "всё время",
}


def local_tz() -> tzinfo:
    return get_settings().tz


def local_now() -> datetime:
    return datetime.now(local_tz())


def today_local() -> date:
    return local_now().date()


def utc_now_iso() -> str:
    """Текущий момент в UTC в формате ISO — так и храним в базе."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def to_local(iso_utc: str) -> datetime:
    moment = datetime.fromisoformat(iso_utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(local_tz())


def short_datetime(iso_utc: str) -> str:
    """``30.11 14:05`` в местном времени."""
    return to_local(iso_utc).strftime("%d.%m %H:%M")


def period_start(period: str, today: date | None = None) -> date | None:
    """Первый день периода (включительно) или ``None`` для «всё время»."""
    today = today or today_local()

    if period == "day":
        return today
    if period == "week":
        return today - timedelta(days=today.weekday())
    if period == "month":
        return today.replace(day=1)
    if period == "year":
        return today.replace(month=1, day=1)
    return None


def period_label(period: str) -> str:
    """Человекочитаемое описание периода: ``за месяц (11.2026)``."""
    today = today_local()
    start = period_start(period, today)
    title = PERIOD_TITLES.get(period, "всё время")

    if start is None:
        return f"за {title}"
    if period == "day":
        return f"за {title} ({today.strftime('%d.%m.%Y')})"
    if period == "week":
        return f"за {title} ({start.strftime('%d.%m')} — {today.strftime('%d.%m.%Y')})"
    if period == "month":
        return f"за {title} ({today.strftime('%m.%Y')})"
    return f"за {title} ({today.year})"
