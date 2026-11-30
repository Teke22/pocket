"""Разбор и форматирование денежных сумм.

Суммы внутри проекта хранятся в копейках (целое число), чтобы избежать
ошибок округления float.
"""

from __future__ import annotations

import os
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from dotenv import load_dotenv

load_dotenv()

CURRENCY = (os.getenv("CURRENCY_SYMBOL") or "₽").strip() or "₽"

_AMOUNT_RE = re.compile(r"\d+(?:\.\d{1,2})?")
_NON_AMOUNT_CHARS = re.compile(r"[^\d.,]")
_MINUS_SIGNS = re.compile(r"[-−]")


def parse_amount(raw: str | None) -> int | None:
    """Превращает строку в сумму в копейках.

    Понимает ``1500``, ``1500,50``, ``1 500.50``, ``500₽``.
    Возвращает ``None``, если разобрать не удалось или сумма <= 0.
    """
    if not raw:
        return None

    # Сумма операции всегда положительная: знак задаёт тип операции.
    if _MINUS_SIGNS.search(raw):
        return None

    digits = _NON_AMOUNT_CHARS.sub("", raw).replace(",", ".")
    if not digits or not _AMOUNT_RE.fullmatch(digits):
        return None

    try:
        value = Decimal(digits)
    except InvalidOperation:
        return None

    if value <= 0:
        return None

    return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_money(kopecks: int, *, with_sign: bool = False) -> str:
    """Форматирует копейки в читаемую строку: ``1 234,50 ₽``."""
    negative = kopecks < 0
    value = Decimal(abs(int(kopecks))) / 100
    text = f"{value:,.2f}".replace(",", " ").replace(".", ",")

    if negative:
        prefix = "-"
    elif with_sign:
        prefix = "+"
    else:
        prefix = ""

    return f"{prefix}{text} {CURRENCY}"
