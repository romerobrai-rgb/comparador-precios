"""Lógica de negocio: cuentas, movimientos, saldos, reportes y presupuestos."""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import categories as cats
from .config import settings
from .models import ADJUST, EXPENSE, INCOME, TRANSFER, Account, Budget, Transaction, User
from .textutils import contains_phrase, normalize


class FinanceError(Exception):
    """Error de negocio con un mensaje apto para mostrar al usuario."""


def now_local() -> datetime:
    return datetime.now(ZoneInfo(settings.timezone)).replace(tzinfo=None)


def today_local() -> date:
    return now_local().date()


# --------------------------------------------------------------------------- usuarios

def get_or_create_user(s: Session, phone: str, name: str | None = None) -> tuple[User, bool]:
    user = s.scalar(select(User).where(User.phone == phone))
    if user:
        if name and not user.name:
            user.name = name
        return user, False
    user = User(phone=phone, name=name)
    s.add(user)
    s.flush()
    cash = Account(user_id=user.id, name="Efectivo", currency=settings.default_currency)
    s.add(cash)
    s.flush()
    user.default_account_id = cash.id
    return user, True


# --------------------------------------------------------------------------- cuentas

ACCOUNT_ALIASES: dict[str, list[str]] = {
    "mercado pago": ["mp", "mercadopago", "mercado"],
    "efectivo": ["cash", "contado", "en mano"],
    "uala": ["uala"],
    "naranja x": ["naranja"],
    "cuenta dni": ["dni"],
    "brubank": ["bru"],
    "personal pay": ["personal pay"],
    "dolares": ["usd", "dolar", "verdes"],
}
_STOPWORDS = {"cuenta", "caja", "ahorro", "de", "del", "la", "el", "mi", "en", "pesos", "tarjeta"}
_PREPOSITIONS = r"(?:con|en|desde|de|del|por|via|vía|a|al|mi|la|el|usando|cuenta)"


def active_accounts(s: Session, user: User) -> list[Account]:
    return list(s.scalars(
        select(Account).where(Account.user_id == user.id, Account.archived.is_(False)).order_by(Account.id)
    ))


def _account_phrases(acc: Account) -> list[tuple[str, int]]:
    """Frases que identifican a una cuenta con su 'fuerza'.

    3 = nombre completo, 2 = una palabra del nombre, 1 = alias genérico.
    Lo que el usuario escribió en el nombre siempre gana sobre los alias.
    """
    name = normalize(acc.name)
    phrases = [(name, 3)]
    for word in name.split():
        if len(word) >= 2 and word not in _STOPWORDS and word != name:
            phrases.append((word, 2))
    phrases += [(a, 1) for a in ACCOUNT_ALIASES.get(name, [])]
    return phrases


def find_account(s: Session, user: User, query: str | None) -> Account:
    if not query:
        raise FinanceError("Indicá el nombre de la cuenta.")
    q = normalize(query)
    q = re.sub(rf"^{_PREPOSITIONS}\s+", "", q).strip()
    accounts = active_accounts(s, user)
    scored: dict[int, tuple[int, Account]] = {}
    for acc in accounts:
        for phrase, strength in _account_phrases(acc):
            score = 0
            if phrase == q:
                score = 10 + strength
            elif len(q) >= 2 and phrase.startswith(q):
                score = 5 + strength
            elif contains_phrase(q, phrase):
                score = strength
            if score and score > scored.get(acc.id, (0, None))[0]:
                scored[acc.id] = (score, acc)
    if not scored:
        names = ", ".join(f"*{a.name}*" for a in accounts)
        raise FinanceError(f"No encontré la cuenta “{query}”. Tus cuentas: {names}.")
    ranked = sorted(scored.values(), key=lambda t: -t[0])
    if len(ranked) > 1 and ranked[0][0] == ranked[1][0]:
        opts = ", ".join(f"*{a.name}*" for sc, a in ranked if sc == ranked[0][0])
        raise FinanceError(f"“{query}” coincide con varias cuentas: {opts}. Sé más específico.")
    return ranked[0][1]


def extract_account(s: Session, user: User, text: str) -> tuple[Account | None, str]:
    """Busca una cuenta mencionada dentro de un texto libre y la quita del texto."""
    norm = normalize(text)
    best = None  # (strength, len, account, match)
    ambiguous = False
    for acc in active_accounts(s, user):
        for phrase, strength in _account_phrases(acc):
            m = contains_phrase(norm, phrase)
            if not m:
                continue
            key = (strength, len(phrase))
            if best is None or key > best[:2]:
                best, ambiguous = (strength, len(phrase), acc, m), False
            elif key == best[:2] and acc.id != best[2].id:
                ambiguous = True
    if not best or ambiguous:
        return None, text
    _, _, acc, m = best
    words = text.split()
    nwords = norm.split()
    target = m.group(0).split()
    for i in range(len(nwords) - len(target) + 1):
        if nwords[i:i + len(target)] == target:
            start = i
            while start > 0 and re.fullmatch(_PREPOSITIONS, nwords[start - 1]):
                start -= 1
            rest = " ".join(words[:start] + words[i + len(target):])
            return acc, rest
    return acc, text


def default_account(s: Session, user: User, currency: str | None = None) -> Account:
    accounts = active_accounts(s, user)
    if currency:
        accounts_cur = [a for a in accounts if a.currency == currency]
        if not accounts_cur:
            raise FinanceError(
                f"No tenés cuentas en {currency}. Creá una con: *nueva cuenta Dólares {currency}*"
            )
        default = next((a for a in accounts_cur if a.id == user.default_account_id), None)
        return default or accounts_cur[0]
    default = next((a for a in accounts if a.id == user.default_account_id), None)
    if default:
        return default
    if not accounts:
        raise FinanceError("No tenés cuentas activas. Creá una con: *nueva cuenta Efectivo*")
    return accounts[0]


def create_account(s: Session, user: User, name: str, currency: str | None, initial: int) -> Account:
    name = re.sub(r"\s+", " ", name).strip().strip("\"'").strip()
    if not name or len(name) > 60:
        raise FinanceError("Indicá un nombre de cuenta válido. Ej: *nueva cuenta Banco Galicia*")
    exists = s.scalar(select(Account).where(Account.user_id == user.id, func.lower(Account.name) == name.lower()))
    if exists and not exists.archived:
        raise FinanceError(f"Ya tenés una cuenta llamada *{exists.name}*.")
    if exists:
        exists.archived = False
        acc = exists
    else:
        acc = Account(user_id=user.id, name=name[:1].upper() + name[1:],
                      currency=currency or settings.default_currency)
        s.add(acc)
        s.flush()
    if initial:
        s.add(Transaction(
            user_id=user.id, kind=ADJUST, amount_cents=initial, account_id=acc.id,
            category=cats.ADJUST_CATEGORY, description="Saldo inicial", occurred_at=now_local(),
        ))
    return acc


def rename_account(s: Session, user: User, old: str, new: str) -> tuple[str, Account]:
    acc = find_account(s, user, old)
    previous = acc.name
    new = new.strip()
    if not new:
        raise FinanceError("Indicá el nuevo nombre.")
    clash = s.scalar(select(Account).where(
        Account.user_id == user.id, func.lower(Account.name) == new.lower(), Account.id != acc.id))
    if clash:
        raise FinanceError(f"Ya existe una cuenta llamada *{clash.name}*.")
    acc.name = new[:1].upper() + new[1:]
    return previous, acc


def archive_account(s: Session, user: User, name: str) -> tuple[Account, int]:
    acc = find_account(s, user, name)
    if len(active_accounts(s, user)) == 1:
        raise FinanceError("No podés archivar tu única cuenta.")
    bal = balances(s, user).get(acc.id, 0)
    acc.archived = True
    if user.default_account_id == acc.id:
        user.default_account_id = next(a.id for a in active_accounts(s, user) if a.id != acc.id)
    return acc, bal


def set_default_account(s: Session, user: User, name: str) -> Account:
    acc = find_account(s, user, name)
    user.default_account_id = acc.id
    return acc


# --------------------------------------------------------------------------- saldos

def balances(s: Session, user: User) -> dict[int, int]:
    result: dict[int, int] = defaultdict(int)
    rows = s.execute(
        select(Transaction.account_id, Transaction.kind, func.sum(Transaction.amount_cents))
        .where(Transaction.user_id == user.id)
        .group_by(Transaction.account_id, Transaction.kind)
    )
    for acc_id, kind, total in rows:
        total = int(total or 0)
        result[acc_id] += total if kind in (INCOME, ADJUST) else -total
    rows = s.execute(
        select(Transaction.dest_account_id, func.sum(Transaction.dest_amount_cents))
        .where(Transaction.user_id == user.id, Transaction.kind == TRANSFER)
        .group_by(Transaction.dest_account_id)
    )
    for acc_id, total in rows:
        result[acc_id] += int(total or 0)
    return dict(result)


def adjust_balance(s: Session, user: User, account_query: str, real_cents: int) -> tuple[Account, int, int]:
    acc = find_account(s, user, account_query)
    current = balances(s, user).get(acc.id, 0)
    diff = real_cents - current
    if diff:
        s.add(Transaction(
            user_id=user.id, kind=ADJUST, amount_cents=diff, account_id=acc.id,
            category=cats.ADJUST_CATEGORY, description="Ajuste manual de saldo", occurred_at=now_local(),
        ))
    return acc, current, diff


# --------------------------------------------------------------------------- movimientos

def _clean_description(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip(" ,.-")
    for _ in range(2):
        text = re.sub(r"(?i)^(de|en|por|para|el|la|los|las|un|una|al|del|con)\s+", "", text).strip()
        text = re.sub(r"(?i)\s+(de|en|por|para|con|el|la|al|del)$", "", text).strip()
    return text[:1].upper() + text[1:] if text else ""


@dataclass
class MovementResult:
    tx: Transaction
    balance_after: int
    budget_alert: str | None = None


def register_movement(
    s: Session, user: User, kind: str, amount: int, text: str,
    when: date | None, currency: str | None, category: str | None,
) -> MovementResult:
    acc, rest = extract_account(s, user, text)
    if acc and currency and acc.currency != currency:
        raise FinanceError(f"La cuenta *{acc.name}* está en {acc.currency}, no en {currency}.")
    if not acc:
        acc = default_account(s, user, currency)
    is_income = kind == INCOME
    if category:
        category = cats.resolve_name(category)
    else:
        category = cats.detect(rest, income=is_income)
    description = _clean_description(rest) or category
    occurred = now_local() if not when or when == today_local() else datetime.combine(when, time(12, 0))
    tx = Transaction(
        user_id=user.id, kind=kind, amount_cents=amount, account_id=acc.id,
        category=category, description=description[:200], occurred_at=occurred,
    )
    s.add(tx)
    s.flush()
    bal = balances(s, user).get(acc.id, 0)
    alert = budget_alert(s, user, category, acc.currency, occurred.date()) if kind == EXPENSE else None
    return MovementResult(tx=tx, balance_after=bal, budget_alert=alert)


def transfer(
    s: Session, user: User, amount: int, src_q: str, dst_q: str,
    rate: float | None, when: date | None,
) -> Transaction:
    src = find_account(s, user, src_q)
    dst = find_account(s, user, dst_q)
    if src.id == dst.id:
        raise FinanceError("El origen y el destino son la misma cuenta.")
    if src.currency != dst.currency and not rate:
        raise FinanceError(
            f"*{src.name}* está en {src.currency} y *{dst.name}* en {dst.currency}. "
            f"Indicá la cotización. Ej: *transferir 100 de {src.name} a {dst.name} a 1.150*"
        )
    dest_amount = amount if src.currency == dst.currency else round(amount * rate)
    occurred = now_local() if not when or when == today_local() else datetime.combine(when, time(12, 0))
    desc = f"{src.name} → {dst.name}"
    if src.currency != dst.currency:
        desc += f" (cotización {rate:g})"
    tx = Transaction(
        user_id=user.id, kind=TRANSFER, amount_cents=amount, account_id=src.id,
        dest_account_id=dst.id, dest_amount_cents=dest_amount,
        category=cats.TRANSFER_CATEGORY, description=desc, occurred_at=occurred,
    )
    s.add(tx)
    s.flush()
    return tx


def recent_transactions(s: Session, user: User, limit: int = 10, account_q: str | None = None) -> list[Transaction]:
    stmt = select(Transaction).where(Transaction.user_id == user.id)
    if account_q:
        acc = find_account(s, user, account_q)
        stmt = stmt.where(or_(Transaction.account_id == acc.id, Transaction.dest_account_id == acc.id))
    stmt = stmt.order_by(Transaction.occurred_at.desc(), Transaction.id.desc()).limit(max(1, min(limit, 50)))
    return list(s.scalars(stmt))


def get_transaction(s: Session, user: User, tx_id: int) -> Transaction:
    tx = s.scalar(select(Transaction).where(Transaction.id == tx_id, Transaction.user_id == user.id))
    if not tx:
        raise FinanceError(f"No encontré el movimiento #{tx_id}.")
    return tx


def delete_transaction(s: Session, user: User, tx_id: int | None = None) -> Transaction:
    if tx_id is None:
        tx = s.scalar(
            select(Transaction).where(Transaction.user_id == user.id).order_by(Transaction.id.desc()).limit(1)
        )
        if not tx:
            raise FinanceError("No hay movimientos para deshacer.")
    else:
        tx = get_transaction(s, user, tx_id)
    # Cargamos relaciones antes de borrar para poder describirlo
    _ = tx.account, tx.dest_account
    s.delete(tx)
    s.flush()
    return tx


def recategorize(s: Session, user: User, tx_id: int, category: str) -> Transaction:
    tx = get_transaction(s, user, tx_id)
    if tx.kind not in (EXPENSE, INCOME):
        raise FinanceError("Solo se puede cambiar la categoría de gastos e ingresos.")
    tx.category = cats.resolve_name(category)
    return tx


# --------------------------------------------------------------------------- reportes

@dataclass
class CurrencySummary:
    currency: str
    income: int = 0
    expense: int = 0
    by_category: dict[str, int] | None = None
    income_by_category: dict[str, int] | None = None
    biggest: list[Transaction] | None = None


def summarize(s: Session, user: User, start: date, end: date) -> dict[str, CurrencySummary]:
    rows = s.execute(
        select(Transaction, Account.currency)
        .join(Account, Account.id == Transaction.account_id)
        .where(
            Transaction.user_id == user.id,
            Transaction.kind.in_([EXPENSE, INCOME]),
            Transaction.occurred_at >= datetime.combine(start, time.min),
            Transaction.occurred_at < datetime.combine(end, time.min),
        )
    ).all()
    out: dict[str, CurrencySummary] = {}
    for tx, cur in rows:
        cs = out.setdefault(cur, CurrencySummary(cur, by_category={}, income_by_category={}, biggest=[]))
        if tx.kind == INCOME:
            cs.income += tx.amount_cents
            cs.income_by_category[tx.category] = cs.income_by_category.get(tx.category, 0) + tx.amount_cents
        else:
            cs.expense += tx.amount_cents
            cs.by_category[tx.category] = cs.by_category.get(tx.category, 0) + tx.amount_cents
            cs.biggest.append(tx)
    for cs in out.values():
        cs.biggest = sorted(cs.biggest, key=lambda t: -t.amount_cents)[:3]
    return out


def expenses_between(s: Session, user: User, start: date, end: date, currency: str) -> int:
    total = s.scalar(
        select(func.sum(Transaction.amount_cents))
        .join(Account, Account.id == Transaction.account_id)
        .where(
            Transaction.user_id == user.id, Transaction.kind == EXPENSE, Account.currency == currency,
            Transaction.occurred_at >= datetime.combine(start, time.min),
            Transaction.occurred_at < datetime.combine(end, time.min),
        )
    )
    return int(total or 0)


def export_csv(s: Session, user: User, start: date, end: date) -> bytes:
    txs = s.scalars(
        select(Transaction).where(
            Transaction.user_id == user.id,
            Transaction.occurred_at >= datetime.combine(start, time.min),
            Transaction.occurred_at < datetime.combine(end, time.min),
        ).order_by(Transaction.occurred_at, Transaction.id)
    ).all()
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["ID", "Fecha", "Tipo", "Cuenta", "Cuenta destino", "Categoría",
                "Descripción", "Monto", "Moneda", "Monto destino"])
    for t in txs:
        sign = -1 if t.kind in (EXPENSE, TRANSFER) else 1
        amount = sign * t.amount_cents / 100
        w.writerow([
            t.id, t.occurred_at.strftime("%Y-%m-%d %H:%M"), t.kind, t.account.name,
            t.dest_account.name if t.dest_account else "", t.category or "", t.description or "",
            f"{amount:.2f}".replace(".", ","), t.account.currency,
            f"{t.dest_amount_cents / 100:.2f}".replace(".", ",") if t.dest_amount_cents else "",
        ])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM para que Excel respete acentos


# --------------------------------------------------------------------------- presupuestos

def month_bounds(d: date) -> tuple[date, date]:
    start = d.replace(day=1)
    end = date(start.year + 1, 1, 1) if start.month == 12 else date(start.year, start.month + 1, 1)
    return start, end


def set_budget(s: Session, user: User, category: str, amount: int) -> Budget:
    name = cats.resolve_name(category)
    budget = s.scalar(select(Budget).where(Budget.user_id == user.id, Budget.category == name))
    if budget:
        budget.amount_cents = amount
    else:
        budget = Budget(user_id=user.id, category=name, amount_cents=amount)
        s.add(budget)
    s.flush()
    return budget


def delete_budget(s: Session, user: User, category: str) -> str:
    name = cats.resolve_name(category)
    budget = s.scalar(select(Budget).where(Budget.user_id == user.id, Budget.category == name))
    if not budget:
        raise FinanceError(f"No tenés presupuesto para *{name}*.")
    s.delete(budget)
    return name


def category_spent(s: Session, user: User, category: str, start: date, end: date, currency: str) -> int:
    total = s.scalar(
        select(func.sum(Transaction.amount_cents))
        .join(Account, Account.id == Transaction.account_id)
        .where(
            Transaction.user_id == user.id, Transaction.kind == EXPENSE,
            Transaction.category == category, Account.currency == currency,
            Transaction.occurred_at >= datetime.combine(start, time.min),
            Transaction.occurred_at < datetime.combine(end, time.min),
        )
    )
    return int(total or 0)


def budgets_status(s: Session, user: User, ref: date | None = None) -> list[tuple[Budget, int]]:
    ref = ref or today_local()
    start, end = month_bounds(ref)
    budgets = s.scalars(select(Budget).where(Budget.user_id == user.id).order_by(Budget.category)).all()
    return [(b, category_spent(s, user, b.category, start, end, settings.default_currency)) for b in budgets]


def budget_alert(s: Session, user: User, category: str, currency: str, ref: date) -> str | None:
    from .formatting import money

    if currency != settings.default_currency:
        return None
    budget = s.scalar(select(Budget).where(Budget.user_id == user.id, Budget.category == category))
    if not budget:
        return None
    start, end = month_bounds(ref)
    spent = category_spent(s, user, category, start, end, currency)
    ratio = spent / budget.amount_cents if budget.amount_cents else 0
    if ratio >= 1:
        return (f"🚨 *Te pasaste del presupuesto de {category}*: llevás {money(spent, currency)} "
                f"de {money(budget.amount_cents, currency)} ({round(ratio * 100)}%).")
    if ratio >= 0.8:
        return (f"⚠️ Ya usaste el {round(ratio * 100)}% del presupuesto de *{category}* "
                f"(te quedan {money(budget.amount_cents - spent, currency)}).")
    return None


def days_left_in_month(ref: date) -> int:
    _, end = month_bounds(ref)
    return (end - ref).days


def previous_period(start: date, end: date, today: date) -> tuple[date, date]:
    """Período comparable anterior. Para el mes en curso compara contra el mismo tramo del mes previo."""
    month_start, month_end = month_bounds(start)
    if start == month_start and end == month_end:
        prev_start = (start - timedelta(days=1)).replace(day=1)
        if start <= today < end:
            span = (today - start).days + 1
            _, prev_month_end = month_bounds(prev_start)
            return prev_start, min(prev_start + timedelta(days=span), prev_month_end)
        return prev_start, start
    length = end - start
    if start <= today < end:
        length = timedelta(days=(today - start).days + 1)
    return start - (end - start), start - (end - start) + length
