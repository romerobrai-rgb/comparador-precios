"""Utilidades de texto y montos."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation


def normalize(text: str) -> str:
    """Minúsculas, sin acentos y con espacios colapsados."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text.lower()).strip()


# Monto: "$1.500", "1500,50", "1.234.567,89", "15k", "2 lucas", "1,5 mil", "usd 100"
AMOUNT_RE = re.compile(
    r"(?<![\w/.,])"
    r"(?:\$|ars|usd|us\$|u\$s)?\s?"
    r"(?P<num>\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?"
    r"|\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?"
    r"|\d+(?:[.,]\d{1,2})?)"
    r"(?:\s?(?P<mult>k|mil|lucas?|palos?|millones|millon)\b)?"
    r"(?![\w/])",
    re.IGNORECASE,
)

_MULT = {
    "k": 1_000, "mil": 1_000, "luca": 1_000, "lucas": 1_000,
    "palo": 1_000_000, "palos": 1_000_000, "millon": 1_000_000, "millones": 1_000_000,
}


def parse_number(raw: str) -> Decimal | None:
    s = raw.strip()
    try:
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?", s):  # 1.234,56
            return Decimal(s.replace(".", "").replace(",", "."))
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?", s):  # 1,234.56
            return Decimal(s.replace(",", ""))
        return Decimal(s.replace(",", "."))
    except InvalidOperation:
        return None


def find_amount(text: str) -> tuple[int, tuple[int, int]] | None:
    """Devuelve (centavos, (inicio, fin)) del primer monto encontrado."""
    m = AMOUNT_RE.search(text)
    if not m:
        return None
    value = parse_number(m.group("num"))
    if value is None:
        return None
    mult = m.group("mult")
    if mult:
        value *= _MULT[normalize(mult)]
    cents = int((value * 100).to_integral_value())
    if cents <= 0:
        return None
    return cents, m.span()


def parse_amount(text: str) -> int | None:
    found = find_amount(text)
    return found[0] if found else None


def strip_span(text: str, span: tuple[int, int]) -> str:
    return re.sub(r"\s+", " ", (text[: span[0]] + " " + text[span[1]:])).strip()


def contains_phrase(haystack_norm: str, phrase_norm: str) -> re.Match | None:
    if not phrase_norm:
        return None
    return re.search(rf"(?<!\w){re.escape(phrase_norm)}(?!\w)", haystack_norm)
