"""Interpreta mensajes en lenguaje natural y los convierte en intenciones."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from .formatting import MESES
from .textutils import find_amount, normalize, parse_amount, strip_span

CURRENCIES = {
    "usd": "USD", "dolar": "USD", "dolares": "USD", "u$s": "USD", "us$": "USD",
    "ars": "ARS", "peso": "ARS", "pesos": "ARS",
    "eur": "EUR", "euro": "EUR", "euros": "EUR",
    "brl": "BRL", "reales": "BRL", "uyu": "UYU",
}


@dataclass
class Intent:
    name: str
    data: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- fechas

_DATE_RE = re.compile(
    r"(?:(?<!\w)(?:el|del|dia|día)\s+)?(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?(?![\d/])",
    re.IGNORECASE,
)


def extract_date(text: str, today: date) -> tuple[date | None, str]:
    """Busca 'ayer', 'anteayer', 'hoy', 'el 15/11', '15/11/2026'. Devuelve (fecha, resto)."""
    norm = normalize(text)
    for word, delta in (("antes de ayer", 2), ("anteayer", 2), ("antier", 2), ("ayer", 1), ("hoy", 0)):
        m = re.search(rf"(?<!\w){word}(?!\w)", norm)
        if m:
            rest = _remove_by_norm_span(text, norm, m.span())
            return today - timedelta(days=delta), rest
    m = _DATE_RE.search(text)
    if m:
        day, month = int(m.group(1)), int(m.group(2))
        year = m.group(3)
        y = today.year if not year else (int(year) + 2000 if len(year) == 2 else int(year))
        try:
            d = date(y, month, day)
        except ValueError:
            return None, text
        if not year and d > today:  # "15/12" escrito en enero => diciembre pasado
            d = date(y - 1, month, day)
        return d, strip_span(text, m.span())
    return None, text


def _remove_by_norm_span(text: str, norm: str, span: tuple[int, int]) -> str:
    # normalize() conserva longitudes salvo espacios repetidos; reconstruimos por palabras.
    words, nwords = text.split(), norm.split()
    target = norm[span[0]:span[1]].split()
    for i in range(len(nwords) - len(target) + 1):
        if nwords[i:i + len(target)] == target:
            return " ".join(words[:i] + words[i + len(target):])
    return text


# --------------------------------------------------------------------------- períodos

def parse_period(text: str, today: date) -> tuple[date, date, str]:
    """Devuelve (desde, hasta_exclusivo, etiqueta)."""
    n = normalize(text)
    if "hoy" in n:
        return today, today + timedelta(days=1), "hoy"
    if "ayer" in n:
        return today - timedelta(days=1), today, "ayer"
    if "semana pasada" in n:
        start = today - timedelta(days=today.weekday() + 7)
        return start, start + timedelta(days=7), "la semana pasada"
    if "semana" in n:
        start = today - timedelta(days=today.weekday())
        return start, today + timedelta(days=1), "esta semana"
    if re.search(r"\b(ano|anio)\b", n):
        y = today.year - 1 if "pasado" in n else today.year
        return date(y, 1, 1), date(y + 1, 1, 1), f"el año {y}"
    if "mes pasado" in n or "mes anterior" in n:
        first = today.replace(day=1)
        prev = (first - timedelta(days=1)).replace(day=1)
        return prev, first, MESES[prev.month - 1] + f" {prev.year}"
    for i, mes in enumerate(MESES, start=1):
        if re.search(rf"\b{mes}\b", n):
            ym = re.search(r"\b(20\d{2})\b", n)
            y = int(ym.group(1)) if ym else (today.year if i <= today.month else today.year - 1)
            start = date(y, i, 1)
            end = date(y + 1, 1, 1) if i == 12 else date(y, i + 1, 1)
            return start, end, f"{mes} {y}"
    start = today.replace(day=1)
    end = date(start.year + 1, 1, 1) if start.month == 12 else date(start.year, start.month + 1, 1)
    return start, end, MESES[today.month - 1] + f" {today.year}"


# --------------------------------------------------------------------------- intents

EXPENSE_VERBS = (
    r"gaste|gasto|gastos|gastamos|pague|pago|pagamos|compre|compra|compramos|egreso|"
    r"saque|salida|abone|abono|debito|-"
)
INCOME_VERBS = (
    r"ingreso|ingresos|ingresaron|cobre|cobro|cobramos|recibi|recibo|me pagaron|me depositaron|"
    r"me transfirieron|me entraron|entraron|entro|gane|ganancia|deposito|\+"
)
TRANSFER_VERBS = r"transferi|transferir|transferencia|transfiero|pase|pasar|paso|movi|mover|muevo"


def _currency_in(text: str) -> tuple[str | None, str]:
    n = normalize(text)
    for word, code in CURRENCIES.items():
        m = re.search(rf"(?<![\w$]){re.escape(word)}(?!\w)", n)
        if m:
            return code, _remove_by_norm_span(text, n, m.span())
    return None, text


def parse(text: str, today: date) -> Intent:  # noqa: C901 - es un router
    raw = text.strip()
    n = normalize(raw)
    n_clean = re.sub(r"[¡!¿?.]+$", "", n).strip()

    if not n_clean or re.fullmatch(r"(hola|buenas|buen dia|buenas tardes|buenas noches|hey|holis)", n_clean):
        return Intent("greeting")
    if re.fullmatch(r"(ayuda|help|menu|comandos|\?|inicio|start|opciones|que puedo hacer)", n_clean):
        return Intent("help")
    if re.fullmatch(r"(ejemplos?|como (lo )?uso|tutorial)", n_clean):
        return Intent("examples")

    # ---- Cuentas
    if re.fullmatch(r"(mis )?cuentas|ver cuentas|listar cuentas", n_clean):
        return Intent("list_accounts")
    m = re.match(r"(?:nueva cuenta|crear cuenta|agregar cuenta|alta cuenta|cuenta nueva)\s+(.+)$", raw, re.I)
    if m:
        rest = m.group(1)
        currency, rest = _currency_in(rest)
        found = find_amount(rest)
        initial = 0
        if found:
            initial, span = found
            rest = strip_span(rest, span)
        rest = re.sub(r"(?i)\s*(con\s+)?(saldo(\s+inicial)?\s*(de)?)\s*$", "", rest).strip()
        rest = re.sub(r"(?i)\s+(con|en)\s*$", "", rest).strip()
        return Intent("create_account", {"name": rest, "currency": currency, "initial": initial})
    m = re.match(r"(?:renombrar|renombra|cambiar nombre)\s+(?:cuenta\s+)?(.+?)\s+(?:a|por)\s+(.+)$", raw, re.I)
    if m:
        return Intent("rename_account", {"old": m.group(1).strip(), "new": m.group(2).strip()})
    m = re.match(r"(?:eliminar|borrar|archivar|cerrar)\s+cuenta\s+(.+)$", raw, re.I)
    if m:
        return Intent("archive_account", {"name": m.group(1).strip()})
    m = re.match(r"(?:cuenta\s+(?:principal|predeterminada|por defecto)|usar\s+cuenta|principal)\s+(.+)$", raw, re.I)
    if m:
        return Intent("set_default_account", {"name": m.group(1).strip()})

    # ---- Ajuste de saldo
    m = re.match(r"(?:ajustar|ajusta|corregir|actualizar)\s+(?:el\s+)?saldo\s+(?:de\s+)?(.+)$", raw, re.I) or \
        re.match(r"saldo\s+real\s+(?:de\s+)?(.+)$", raw, re.I)
    if m:
        rest = m.group(1)
        found = find_amount(rest)
        if not found:
            return Intent("error", {"msg": "Indicá el saldo real. Ej: *ajustar saldo banco 150.000*"})
        cents, span = found
        name = re.sub(r"(?i)\s+(a|en|es|=)\s*$", "", strip_span(rest, span)).strip()
        return Intent("adjust_balance", {"account": name, "amount": cents})

    # ---- Saldos
    m = re.fullmatch(r"(?:saldos?|balance|cuanto tengo|plata|disponible|patrimonio)(?:\s+(?:de|en)?\s*(.+))?", n_clean)
    if m:
        return Intent("balance", {"account": m.group(1)})

    # ---- Transferencias
    m = re.match(rf"(?:{TRANSFER_VERBS})\s+(.+)$", n_clean)
    if m:
        body_raw = re.sub(rf"(?i)^\s*(?:{_accentless(TRANSFER_VERBS)})\s+", "", raw)
        return _parse_transfer(body_raw, today)

    # ---- Movimientos
    m = re.fullmatch(r"(?:movimientos|ultimos|historial|ultimos movimientos|ver movimientos|lista)(?:\s+(\d+))?(?:\s+(?:de|en)\s+(.+))?", n_clean)
    if m:
        return Intent("list_transactions", {"limit": int(m.group(1) or 10), "account": m.group(2)})
    if re.fullmatch(r"(deshacer|borrar ultimo|eliminar ultimo|anular ultimo|undo|borrar el ultimo|me equivoque)", n_clean):
        return Intent("undo")
    m = re.fullmatch(r"(?:borrar|eliminar|anular)\s+(?:movimiento\s+)?#?(\d+)", n_clean)
    if m:
        return Intent("delete_transaction", {"id": int(m.group(1))})
    m = re.fullmatch(r"(?:categoria|cambiar categoria|recategorizar)\s+#?(\d+)\s+(?:a\s+)?(.+)", n_clean)
    if m:
        return Intent("recategorize", {"id": int(m.group(1)), "category": m.group(2)})

    # ---- Reportes
    if re.match(r"(resumen|reporte|informe|estadisticas|como voy|balance del mes)\b", n_clean):
        return Intent("summary", {"period": n_clean})
    m = re.fullmatch(r"(?:gastos|en que gaste|categorias de gasto|gastos por categoria)(?:\s+(.+))?", n_clean)
    if m:
        return Intent("summary", {"period": m.group(1) or "", "only_expenses": True})
    if re.fullmatch(r"(exportar|export|descargar|csv|excel|planilla)(\s+.+)?", n_clean):
        return Intent("export", {"period": n_clean})

    # ---- Presupuestos
    if re.fullmatch(r"(presupuestos?|mis presupuestos|limites?)", n_clean):
        return Intent("list_budgets")
    m = re.match(r"(?:borrar|eliminar|quitar)\s+(?:presupuesto|limite)\s+(.+)$", n_clean)
    if m:
        return Intent("delete_budget", {"category": m.group(1)})
    m = re.match(r"(?:presupuesto|limite|tope)\s+(?:de\s+|para\s+)?(.+)$", raw, re.I)
    if m:
        rest = m.group(1)
        found = find_amount(rest)
        if not found:
            return Intent("error", {"msg": "Ej: *presupuesto comida 80.000* (límite mensual)"})
        cents, span = found
        cat = re.sub(r"(?i)\s+(de|en|por mes|mensual|al mes)\s*$", "", strip_span(rest, span)).strip()
        cat = re.sub(r"(?i)\s*(por mes|mensual|al mes)\s*", " ", cat).strip()
        return Intent("set_budget", {"category": cat, "amount": cents})

    if re.fullmatch(r"(categorias|ver categorias|lista de categorias)", n_clean):
        return Intent("list_categories")

    # ---- Ingresos / Gastos (la fecha puede venir al principio: "ayer gasté 500...")
    _, without_date = extract_date(raw, today)
    n_clean = normalize(without_date)
    m = re.match(rf"(?:{INCOME_VERBS})(?:\s+|(?=\d))(.*)$", n_clean)
    if m and parse_amount(raw):
        return _parse_movement("income", raw, today, verb_re=INCOME_VERBS)
    m = re.match(rf"(?:{EXPENSE_VERBS})(?:\s+|(?=\d))(.*)$", n_clean)
    if m and parse_amount(raw):
        return _parse_movement("expense", raw, today, verb_re=EXPENSE_VERBS)
    if re.match(r"(sueldo|aguinaldo|cobro)\b", n_clean) and parse_amount(raw):
        return _parse_movement("income", raw, today, verb_re="")
    if parse_amount(raw):
        # Sin verbo: asumimos gasto (es lo más frecuente) -> "1500 cafe"
        return _parse_movement("expense", raw, today, verb_re="")

    return Intent("unknown", {"text": raw})


def _parse_movement(kind: str, raw: str, today: date, verb_re: str) -> Intent:
    when, text = extract_date(raw.strip(), today)
    if verb_re:
        text = re.sub(rf"(?i)^\s*(?:{_accentless(verb_re)})(?:\s+|(?=\d))", "", text)
    currency, text = _currency_in(text)
    found = find_amount(text)
    assert found  # validado por el llamador
    cents, span = found
    rest = strip_span(text, span)
    # Categoría explícita con hashtag: "1500 cafe #trabajo"
    tag = None
    mt = re.search(r"#([\wáéíóúñ]+(?:[ _-][\wáéíóúñ]+)?)", rest, re.I)
    if mt:
        tag = mt.group(1).replace("_", " ")
        rest = (rest[: mt.start()] + rest[mt.end():]).strip()
    rest = re.sub(r"(?i)^(de|en|por|para|el|la|los|las|un|una)\s+", "", rest).strip()
    return Intent(kind, {
        "amount": cents, "text": rest, "date": when, "currency": currency, "category": tag,
    })


def _accentless(pattern: str) -> str:
    """Permite que los verbos coincidan con o sin tilde (gasté / gaste)."""
    repl = {"a": "[aá]", "e": "[eé]", "i": "[ií]", "o": "[oó]", "u": "[uú]"}
    out = []
    escape = False
    for ch in pattern:
        if escape:
            out.append(ch)
            escape = False
        elif ch == "\\":
            out.append(ch)
            escape = True
        else:
            out.append(repl.get(ch, ch))
    return "".join(out)


def _parse_transfer(body: str, today: date) -> Intent:
    when, body = extract_date(body, today)
    found = find_amount(body)
    if not found:
        return Intent("error", {"msg": "Ej: *transferir 20.000 de banco a efectivo*"})
    cents, span = found
    rest = strip_span(body, span)
    m = re.match(
        r"(?i)(?:de(?:sde)?\s+)?(?:la\s+)?(?:cuenta\s+)?(.+?)\s+(?:a|hacia|para|al)\s+"
        r"(?:la\s+)?(?:cuenta\s+)?(.+?)"
        r"(?:\s+(?:a|al|cotizaci[oó]n|cot|tc|tipo de cambio)\s+\$?\s*([\d.,]+))?\s*$",
        rest,
    )
    if not m:
        return Intent("error", {"msg": "Decime origen y destino. Ej: *transferir 20.000 de banco a efectivo*"})
    rate = None
    if m.group(3):
        rate_cents = parse_amount(m.group(3))
        rate = rate_cents / 100 if rate_cents else None
    return Intent("transfer", {
        "amount": cents, "from": m.group(1).strip(), "to": m.group(2).strip(),
        "rate": rate, "date": when,
    })
