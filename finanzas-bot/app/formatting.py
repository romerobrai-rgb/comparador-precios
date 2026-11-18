"""Formato de mensajes para WhatsApp (negritas con *, cursivas con _)."""
from __future__ import annotations

from datetime import date, datetime

MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]

CURRENCY_SYMBOL = {"ARS": "$", "USD": "US$", "EUR": "€", "BRL": "R$", "UYU": "$U"}


def money(cents: int, currency: str = "ARS", signed: bool = False) -> str:
    negative = cents < 0
    cents = abs(cents)
    units, rem = divmod(cents, 100)
    body = f"{units:,}".replace(",", ".")
    if rem:
        body += f",{rem:02d}"
    sym = CURRENCY_SYMBOL.get(currency, currency)
    sign = "-" if negative else ("+" if signed and cents else "")
    return f"{sign}{sym} {body}"


def bar(ratio: float, width: int = 10) -> str:
    ratio = max(0.0, ratio)
    filled = min(width, round(ratio * width))
    return "▓" * filled + "░" * (width - filled)


def pct(part: int, total: int) -> str:
    if not total:
        return "0%"
    return f"{round(part * 100 / total)}%"


def short_date(d: datetime | date, today: date | None = None) -> str:
    dd = d.date() if isinstance(d, datetime) else d
    if today:
        if dd == today:
            return "hoy"
        if (today - dd).days == 1:
            return "ayer"
    return f"{DIAS[dd.weekday()]} {dd.day:02d}/{dd.month:02d}"


def month_name(year: int, month: int) -> str:
    return f"{MESES[month - 1]} {year}"
